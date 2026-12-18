"""
LiteLLM Gateway Implementation.

Default gateway for BYOK mode using LiteLLM for unified API access
to 100+ LLM providers.

Performance features:
- Background prewarming to avoid cold-start latency
- Shared module instance across gateway instances
"""

import asyncio
import base64
import concurrent.futures
import json
import logging
import os
import re
import threading
import time
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

from .base import (
    AuthenticationError,
    Cost,
    GatewayError,
    GatewayInterface,
    GatewayResponse,
    InvalidRequestError,
    Message,
    ModelNotFoundError,
    RateLimitError,
    StreamChunk,
    TaskBudgetExceeded,
    TaskTokenBudget,
    ToolDefinition,
    Usage,
)
from ..credentials import provider_api_key, sync_provider_env
from ..model_studio import (
    METERED_PROVIDERS,
    STUDIO_PROVIDERS,
    TOKEN_PLAN_PROVIDER,
    explain_failure,
    is_plan_model,
    is_qwen4,
    mark_explicit_cache,
    output_limit,
    thinking_options,
    validate_metered_route,
    validate_token_plan_route,
)
from ..model_specs import (
    normalize_model_for_provider,
    normalize_provider_id,
    split_hf_provider_suffix,
    split_provider_model_ref,
)
from ..registry import PROVIDERS, ProviderCategory, ProviderDef
from ..zai import (
    ZAI_PROVIDER,
    explain_zai_failure,
    is_forced_thinking_model,
    zai_reasoning_options,
)

logger = logging.getLogger(__name__)


_LOCAL_DUMMY_API_KEYS = {
    "lmstudio": "sk-local-lmstudio-dummy",
    "vllm": "sk-local-vllm-dummy",
    "ds4": "sk-local-ds4-dummy",
    "sglang": "sk-local-sglang-dummy",
}


# LiteLLM 1.91 treats a Gemini model as Gemini 3 or newer only when its name
# contains "gemini-3". Gemini 4 and later then miss the thinking-level mapping,
# the 1.0 default temperature and the thought-signature fallback, so the
# gateway applies those itself for later generations on the Gemini API. The
# gateway also sends thinking levels for Gemini 3, which the generic
# reasoning mapping drops for Google.
_GEMINI_GENERATION = re.compile(r"^gemini-(\d+)(?:[.-]|$)")
_GEMINI_THINKING_ORDER = ("minimal", "low", "medium", "high", "xhigh")
# Google's documented placeholder for a function call without a signature,
# the same value LiteLLM sends for Gemini 3.
_GEMINI_DUMMY_THOUGHT_SIGNATURE = base64.b64encode(b"skip_thought_signature_validator").decode()


def _gemini_generation(provider: str, model: str) -> int:
    """Gemini model generation on the Gemini API, or 0 for anything else."""
    if (provider or "").lower() not in {"google", "gemini"}:
        return 0
    match = _GEMINI_GENERATION.match((model or "").lower().split("/")[-1])
    return int(match[1]) if match else 0


def _gemini_thinking_level(model: str, level: Optional[str]) -> Optional[str]:
    """Map a provider-neutral reasoning level to a level the Gemini model accepts.

    ``off`` becomes the lowest supported level (Gemini 4 cannot turn thinking
    off) and ``max`` the highest. A level the model does not document moves to
    the nearest one it does, so ``minimal`` becomes ``low`` on Neon.
    """
    if not level:
        return None
    value = str(level).strip().lower()
    from superqode.codegem.profiles import resolve_profile

    try:
        profile = resolve_profile(model, "google")
    except ValueError:
        return None
    allowed = [item for item in _GEMINI_THINKING_ORDER if item in (profile.thinking_levels or ())]
    if not allowed:
        allowed = ["low", "medium", "high"]
    if value in {"off", "none", "disable", "disabled"}:
        return allowed[0]
    if value == "max":
        return allowed[-1]
    if value not in _GEMINI_THINKING_ORDER:
        return None
    if value in allowed:
        return value
    wanted = _GEMINI_THINKING_ORDER.index(value)
    return min(allowed, key=lambda item: abs(_GEMINI_THINKING_ORDER.index(item) - wanted))


def _has_thought_signature(call: Dict[str, Any]) -> bool:
    if "__thought__" in str(call.get("id") or ""):
        return True
    for owner in (call, call.get("function")):
        fields = owner.get("provider_specific_fields") if isinstance(owner, dict) else None
        if isinstance(fields, dict) and fields.get("thought_signature"):
            return True
    return False


def apply_gemini_next_request_shaping(
    provider: str,
    model: str,
    request_kwargs: Dict[str, Any],
    reasoning_effort: Optional[str],
) -> None:
    """Send the chosen thinking level to Gemini 3 and newer on the Gemini API.

    Without a level, Google's default applies (``high`` for Gemini 4 Neon).
    Gemini 4 and newer also get the request handling LiteLLM gives Gemini 3.
    """
    generation = _gemini_generation(provider, model)
    if generation < 3:
        return
    level = _gemini_thinking_level(model, reasoning_effort)
    has_config = any(
        key in request_kwargs for key in ("thinkingConfig", "thinking_config", "thinking")
    )
    if level and not has_config:
        request_kwargs.pop("reasoning_effort", None)
        # "off" keeps the lowest level and hides thought summaries.
        show = str(reasoning_effort).strip().lower() not in {"off", "none", "disable", "disabled"}
        request_kwargs["thinkingConfig"] = {"thinkingLevel": level, "includeThoughts": show}
    elif generation >= 4 and not has_config and request_kwargs.get("stream") is True:
        # Gemini 4 defaults to deep thinking (high on Neon). Request thought
        # summaries on streaming calls so the UI shows live progress instead of
        # waiting silently until thinking finishes.
        request_kwargs["thinkingConfig"] = {"includeThoughts": True}
    if generation < 4:
        return
    # Google recommends keeping the default temperature of 1.0.
    if request_kwargs.get("temperature") is None:
        request_kwargs["temperature"] = 1.0
    for message in request_kwargs.get("messages") or []:
        calls = message.get("tool_calls") if isinstance(message, dict) else None
        if not calls:
            continue
        signed = []
        for call in calls:
            if isinstance(call, dict) and not _has_thought_signature(call):
                fields = dict(call.get("provider_specific_fields") or {})
                fields["thought_signature"] = _GEMINI_DUMMY_THOUGHT_SIGNATURE
                call = {**call, "provider_specific_fields": fields}
            signed.append(call)
        message["tool_calls"] = signed


def _local_dummy_api_key(provider: str) -> str:
    return _LOCAL_DUMMY_API_KEYS.get(provider, "sk-local-dummy")


def _request_api_key(provider: str, provider_def: ProviderDef) -> Optional[str]:
    if (
        provider_def.category == ProviderCategory.LOCAL
        and provider_def.litellm_prefix == "openai/"
        and not provider_def.env_vars
    ):
        return _local_dummy_api_key(provider)
    return provider_api_key(provider_def)


def _resolve_provider_def(provider: Optional[str]) -> Optional[ProviderDef]:
    """Curated registry def, else a models.dev-synthesized one (imported lazily
    to avoid a circular import at module load)."""
    if not provider:
        return None
    curated = PROVIDERS.get(provider)
    if curated is not None:
        return curated
    try:
        from ..dynamic import resolve_provider_def

        return resolve_provider_def(provider)
    except Exception:  # noqa: BLE001 - resolution is best-effort
        return None


# Module-level shared state for prewarming
_litellm_module = None
_litellm_lock = threading.Lock()
_prewarm_task: Optional[asyncio.Task] = None
_prewarm_complete = threading.Event()


def _load_litellm():
    """Load and configure litellm module (thread-safe)."""
    global _litellm_module
    with _litellm_lock:
        if _litellm_module is None:
            # Avoid a blocking GitHub HTTP fetch on every fresh worker process.
            os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
            import litellm

            litellm.drop_params = True  # Drop unsupported params
            litellm.set_verbose = False
            litellm.suppress_debug_info = True
            _litellm_module = litellm
            _prewarm_complete.set()
    return _litellm_module


def _extract_cached_tokens(usage_obj: Any) -> int:
    """Extract prompt-cache hit token count from provider usage dicts or objects."""
    if usage_obj is None:
        return 0

    def _get(obj: Any, key: str) -> Any:
        if isinstance(obj, dict):
            return obj.get(key)
        return getattr(obj, key, None)

    for key in ("cached_tokens", "cache_read_input_tokens", "cache_read", "cacheRead"):
        raw = _get(usage_obj, key)
        if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
            return int(raw)
    for details_key in ("prompt_tokens_details", "input_tokens_details"):
        details = _get(usage_obj, details_key)
        if details is not None:
            raw = _get(details, "cached_tokens")
            if isinstance(raw, (int, float)) and not isinstance(raw, bool) and raw > 0:
                return int(raw)
    return 0


class LiteLLMGateway(GatewayInterface):
    """LiteLLM-based gateway for BYOK mode.

    Uses LiteLLM to provide unified access to 100+ LLM providers.

    Performance:
        Call prewarm() during app startup to load litellm in background,
        avoiding ~500-800ms cold-start on first LLM request.
    """

    # Class-level executor for background tasks
    _executor = concurrent.futures.ThreadPoolExecutor(max_workers=2)

    def __init__(
        self,
        track_costs: bool = True,
        timeout: float = 300.0,
    ):
        self.track_costs = track_costs
        self.timeout = timeout

    @classmethod
    def prewarm(cls) -> None:
        """Start prewarming litellm in background thread.

        Call this during app startup for faster first LLM request.
        Non-blocking - returns immediately while loading happens in background.

        Example:
            # In app startup
            LiteLLMGateway.prewarm()

            # Later, first request will be fast
            gateway = LiteLLMGateway()
            await gateway.chat_completion(...)
        """
        if _prewarm_complete.is_set():
            return  # Already loaded

        # Submit to thread pool (non-blocking)
        cls._executor.submit(_load_litellm)

    @classmethod
    async def prewarm_async(cls) -> None:
        """Async version of prewarm - await to ensure litellm is loaded.

        Use this if you want to wait for prewarming to complete.
        """
        if _prewarm_complete.is_set():
            return

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(cls._executor, _load_litellm)

    @classmethod
    def is_prewarmed(cls) -> bool:
        """Check if litellm has been loaded."""
        return _prewarm_complete.is_set()

    @classmethod
    def wait_for_prewarm(cls, timeout: float = 5.0) -> bool:
        """Wait for prewarming to complete.

        Args:
            timeout: Maximum seconds to wait

        Returns:
            True if prewarmed, False if timeout
        """
        return _prewarm_complete.wait(timeout=timeout)

    def _get_litellm(self):
        """Get litellm module (uses shared prewarmed instance if available)."""
        global _litellm_module
        if _litellm_module is not None:
            return _litellm_module

        # Not prewarmed - load synchronously (will be cached for next time)
        try:
            return _load_litellm()
        except ImportError as e:
            raise GatewayError("LiteLLM is not installed. Install with: pip install litellm") from e

    def get_model_string(self, provider: str, model: str) -> str:
        """Get the full model string for LiteLLM.

        Args:
            provider: Provider ID (e.g., "anthropic")
            model: Model ID (e.g., "claude-opus-4-8")

        Returns:
            Full model string for LiteLLM (e.g., "anthropic/claude-opus-4-8")
        """
        provider = normalize_provider_id(provider)
        model = normalize_model_for_provider(provider, model)

        # LiteLLM exposes two Ollama backends:
        #   ollama/X      -> POST /api/generate (no tool support)
        #   ollama_chat/X -> POST /api/chat     (full tool support)
        # The provider registry historically used ``ollama/``, which
        # silently dropped every tool call. Always route through the chat
        # endpoint so tool-using agents work out of the box. Plain text
        # completions still work fine on /api/chat.
        if provider == "ollama":
            if model.startswith("ollama_chat/"):
                return model
            if model.startswith("ollama/"):
                model = model[len("ollama/") :]
            return f"ollama_chat/{model}"

        provider_def = _resolve_provider_def(provider)

        if provider_def:
            # OpenAI models should always be provider-qualified for LiteLLM
            # to avoid "LLM Provider NOT provided" on newer model IDs.
            if provider == "openai":
                if self._requires_openai_responses(provider, model):
                    return f"openai/responses/{model.split('/')[-1]}"
                if model.startswith("openai/"):
                    return model
                return f"openai/{model}"

            if provider_def.litellm_prefix:
                # Don't double-prefix
                if model.startswith(provider_def.litellm_prefix):
                    return model
                return f"{provider_def.litellm_prefix}{model}"

        # Unknown provider - try as-is
        return model

    @staticmethod
    def _requires_openai_responses(provider: str, model: str) -> bool:
        """These models require Responses for the agent's function calls."""
        model_id = model.split("/")[-1]
        return provider == "openai" and any(
            model_id == name or model_id.startswith(f"{name}-")
            for name in ("gpt-6.1-sol", "gpt-6-astra")
        )

    @classmethod
    def _apply_openai_responses_shaping(
        cls, provider: str, model: str, request_kwargs: Dict[str, Any]
    ) -> None:
        if not cls._requires_openai_responses(provider, model):
            return
        # These models always reason and reject sampling controls.
        for key in ("temperature", "top_p", "top_logprobs", "logprobs"):
            request_kwargs.pop(key, None)
        extra_body = dict(request_kwargs.get("extra_body") or {})
        if request_kwargs.get("stream"):
            # Preserve streaming through LiteLLM's Chat-to-Responses bridge.
            extra_body["stream"] = True
        effort = request_kwargs.pop("reasoning_effort", None)
        if effort is not None:
            if effort in ("none", "minimal", "off"):
                effort = "low"
            # Older LiteLLM model tables drop reasoning_effort for new IDs.
            # Its Responses bridge accepts the native shape through extra_body.
            extra_body["reasoning"] = {"effort": effort}
        if extra_body:
            request_kwargs["extra_body"] = extra_body

    def _get_model_candidates(self, provider: str, model: str) -> List[str]:
        """Return model candidates to try in order for provider/model pair."""
        primary = self.get_model_string(provider, model) if provider != "unknown" else model
        candidates = [primary]

        # Compatibility fallbacks for OpenAI rollout lag by account/region.
        if provider == "openai":
            model_base = model.split("/")[-1]
            fallback_map = {
                "gpt-5.4": "openai/gpt-5.2",
                "gpt-5.4-pro": "openai/gpt-5.2-pro",
                # OpenAI may expose gpt-5-codex while gpt-5.3-codex
                # is still rolling out by account/region.
                "gpt-5.3-codex": "openai/gpt-5-codex",
            }
            fallback = fallback_map.get(model_base)
            if fallback and fallback not in candidates:
                candidates.append(fallback)

        return candidates

    @staticmethod
    def _is_model_not_found_error(error: Exception) -> bool:
        """Best-effort check for model-not-found style provider errors."""
        msg = str(error).lower()
        patterns = [
            "modelnotfound",
            "model not found",
            "invalid model",
            "does not exist",
            "not available",
        ]
        return any(pattern in msg for pattern in patterns)

    @staticmethod
    def _is_retryable_provider_transport_error(error: Exception) -> bool:
        """Detect provider transport/client errors where trying next model can recover."""
        msg = str(error).lower()
        # Observed with LiteLLM/OpenAI for some unreleased model aliases:
        # "APIConnectionError ... argument of type 'NoneType' is not iterable"
        return "noneType".lower() in msg and "not iterable" in msg

    # Transient-overload retry tuning. Hosted providers rate-limit (429/529),
    # and local servers (Ollama, vLLM, LM Studio) briefly 503 under load;
    # honoring Retry-After and backing off beats failing the whole agent turn.
    RATE_LIMIT_RETRIES_ENV = "SUPERQODE_RATE_LIMIT_RETRIES"
    _RATE_LIMIT_DEFAULT_RETRIES = 3
    _RATE_LIMIT_BASE_DELAY = 1.5
    _RATE_LIMIT_MAX_DELAY = 30.0
    # If the provider explicitly asks for a longer pause than this, surface
    # the error instead of silently hanging an interactive session.
    _RATE_LIMIT_MAX_HONORED_RETRY_AFTER = 60.0

    _QUOTA_ERROR_HINTS = {
        "insufficient_quota": "Check API credits and the usage limits for this key's project and organization.",
        "credit_balance_exhausted": "The API credit balance is exhausted. Check API billing.",
        "organization_usage_limit_exceeded": "The organization API usage limit was reached. Check its limits.",
        "organization_spend_limit_exceeded": "The organization API spend limit was reached. Check its limits.",
        "project_spend_limit_exceeded": "The project API spend limit was reached. Check its limits.",
    }

    @classmethod
    def _quota_error_code(cls, error: Exception) -> Optional[str]:
        """Identify permanent quota failures without displaying raw response data."""
        body = getattr(error, "body", None)
        if not isinstance(body, dict):
            response = getattr(error, "response", None)
            try:
                body = response.json() if response is not None else None
            except Exception:
                body = None
        if isinstance(body, dict):
            details = body.get("error", body)
            if isinstance(details, dict):
                for field in ("code", "type"):
                    code = details.get(field)
                    if isinstance(code, str) and code in cls._QUOTA_ERROR_HINTS:
                        return code
        # Some LiteLLM adapters retain the provider code only in the message.
        message = str(error).lower()
        for code in cls._QUOTA_ERROR_HINTS:
            if code in message:
                return code
        return None

    @classmethod
    def _is_transient_overload_error(cls, error: Exception) -> bool:
        """Rate limits / momentary overload: the same request can succeed shortly."""
        if cls._quota_error_code(error) is not None:
            return False
        if "ratelimit" in type(error).__name__.lower():
            return True
        msg = str(error).lower()
        patterns = (
            "rate limit",
            "rate_limit",
            "too many requests",
            "429",
            "overloaded",
            "service unavailable",
            "503",
            "529",
            "server is busy",
            "at capacity",
        )
        return any(p in msg for p in patterns)

    @staticmethod
    def _retry_after_seconds(error: Exception) -> Optional[float]:
        """Extract Retry-After (seconds or ms) from a provider exception."""
        headers = None
        for attr in ("response", "http_response"):
            response = getattr(error, attr, None)
            if response is not None and getattr(response, "headers", None) is not None:
                headers = response.headers
                break
        if headers is None:
            headers = getattr(error, "headers", None)
        if headers is None:
            return None
        try:
            raw_ms = headers.get("retry-after-ms")
            if raw_ms:
                return max(0.0, float(raw_ms) / 1000.0)
            raw = headers.get("retry-after")
            if raw:
                return max(0.0, float(raw))
        except (TypeError, ValueError, AttributeError):
            return None
        return None

    @classmethod
    def _rate_limit_retries(cls) -> int:
        raw = os.environ.get(cls.RATE_LIMIT_RETRIES_ENV, "").strip()
        if raw:
            try:
                return max(0, int(raw))
            except ValueError:
                pass
        return cls._RATE_LIMIT_DEFAULT_RETRIES

    @classmethod
    def _rate_limit_delay(cls, attempt: int, error: Exception) -> Optional[float]:
        """Delay before retry ``attempt`` (0-based), or None to give up."""
        import random

        retry_after = cls._retry_after_seconds(error)
        if retry_after is not None:
            if retry_after > cls._RATE_LIMIT_MAX_HONORED_RETRY_AFTER:
                return None
            return retry_after
        return min(
            cls._RATE_LIMIT_MAX_DELAY, cls._RATE_LIMIT_BASE_DELAY * (2**attempt)
        ) + random.uniform(0, 0.5)

    async def _acompletion_with_retry(self, request_kwargs: Dict[str, Any]):
        """``litellm.acompletion`` with bounded backoff on transient overload.

        Non-transient errors propagate immediately so the caller's
        model-candidate failover logic can handle them.
        """
        # LiteLLM 1.85 imports its proxy MCP handler whenever *any* tools are
        # present, before it checks whether they are MCP tools. That optional
        # proxy path imports FastAPI, which is intentionally absent from a
        # normal SuperQode tool install. SuperQode owns MCP orchestration and
        # sends ordinary model tool definitions here, so bypass that handler.
        request_kwargs.setdefault("_skip_mcp_handler", True)
        litellm = self._get_litellm()
        routed_model = request_kwargs.get("model", "")
        if routed_model.startswith("openai/responses/") and self._requires_openai_responses(
            "openai", routed_model
        ):
            # Unknown models are fake-streamed by older LiteLLM catalogs.
            # Register capabilities only, retaining any existing pricing metadata.
            model_id = routed_model.split("/")[-1]
            model_key = f"openai/{model_id}"
            info = dict(litellm.model_cost.get(model_key, litellm.model_cost.get(model_id, {})))
            capabilities = dict(
                llm_provider="openai",
                mode="responses",
                supports_native_streaming=True,
                supports_function_calling=True,
                supports_reasoning=True,
            )
            if any(info.get(key) != value for key, value in capabilities.items()):
                info.update(capabilities)
                litellm.register_model({model_key: info})
        from superqode.evaluation.usage_scope import current_usage_scope

        metered = current_usage_scope() is not None
        if metered:
            request_kwargs["num_retries"] = 0
        retries = 0 if metered else self._rate_limit_retries()
        attempt = 0
        while True:
            try:
                return await litellm.acompletion(**request_kwargs)
            except Exception as e:
                if attempt >= retries or not self._is_transient_overload_error(e):
                    raise
                delay = self._rate_limit_delay(attempt, e)
                if delay is None:
                    raise
                logger.warning(
                    "Provider overloaded/rate-limited (%s); retrying in %.1fs (attempt %d/%d)",
                    type(e).__name__,
                    delay,
                    attempt + 1,
                    retries,
                )
                attempt += 1
                await asyncio.sleep(delay)

    def _setup_provider_env(self, provider: str) -> None:
        """Set up environment for a provider if needed."""
        provider_def = _resolve_provider_def(provider)
        if not provider_def:
            return

        # Dynamic (models.dev-synthesized) providers route as OpenAI-compatible
        # with api_base/api_key passed explicitly per-request (see
        # chat_completion). Don't mutate global OPENAI_* env here  -  that would
        # clobber a user's real OpenAI credentials.
        if provider_def.dynamic:
            return

        # Handle base URL for local/custom providers
        if provider_def.base_url_env:
            base_url = os.environ.get(provider_def.base_url_env)
            if not base_url and provider_def.default_base_url:
                # Set default base URL if not configured
                os.environ[provider_def.base_url_env] = provider_def.default_base_url
                base_url = provider_def.default_base_url

            # For Ollama, configure LiteLLM via OLLAMA_API_BASE environment variable
            # LiteLLM 1.80.11 uses OLLAMA_API_BASE env var (not ollama_base_url attribute)
            if provider == "ollama" and base_url:
                # Set both OLLAMA_HOST (our convention) and OLLAMA_API_BASE (LiteLLM convention)
                os.environ["OLLAMA_HOST"] = base_url
                os.environ["OLLAMA_API_BASE"] = base_url

            # For LM Studio - configure for local OpenAI-compatible API
            if provider == "lmstudio" and base_url:
                # LM Studio uses OpenAI-compatible API at /v1
                # Set OPENAI_API_BASE to the base URL (already includes /v1)
                clean_url = base_url.rstrip("/")
                os.environ["OPENAI_API_BASE"] = clean_url
                # Also set the provider-specific env var
                os.environ["LMSTUDIO_HOST"] = clean_url
                # For local LM Studio, set a dummy API key to avoid LiteLLM auth errors
                # Local servers typically don't require authentication
                os.environ.setdefault("OPENAI_API_KEY", _local_dummy_api_key(provider))

            # For vLLM - configure for OpenAI-compatible API
            if provider == "vllm" and base_url:
                # vLLM uses OpenAI-compatible API at /v1
                # Set OPENAI_API_BASE to the base URL (already includes /v1)
                clean_url = base_url.rstrip("/")
                os.environ["OPENAI_API_BASE"] = clean_url
                # Also set the provider-specific env var
                os.environ["VLLM_HOST"] = clean_url
                # For local vLLM, set a dummy API key to avoid LiteLLM auth errors
                # Local servers typically don't require authentication
                os.environ.setdefault("OPENAI_API_KEY", _local_dummy_api_key(provider))

            # DS4 server exposes an OpenAI-compatible API at /v1
            if provider == "ds4" and base_url:
                clean_url = base_url.rstrip("/")
                os.environ["OPENAI_API_BASE"] = clean_url
                os.environ["DS4_HOST"] = clean_url
                os.environ.setdefault("OPENAI_API_KEY", _local_dummy_api_key(provider))

            # For SGLang - configure for OpenAI-compatible API
            if provider == "sglang" and base_url:
                # SGLang uses OpenAI-compatible API at /v1
                # Set OPENAI_API_BASE to the base URL (already includes /v1)
                clean_url = base_url.rstrip("/")
                os.environ["OPENAI_API_BASE"] = clean_url
                # Also set the provider-specific env var
                os.environ["SGLANG_HOST"] = clean_url
                # For local SGLang, set a dummy API key to avoid LiteLLM auth errors
                # Local servers typically don't require authentication
                os.environ.setdefault("OPENAI_API_KEY", _local_dummy_api_key(provider))

            # MLX is handled directly, not through LiteLLM, so no env setup needed

            # Generic local OpenAI-compatible servers (llama.cpp, openai-compatible,
            # and any future local runtime). They route via litellm's openai/ path,
            # which needs OPENAI_API_BASE pointed at the local server; without this
            # they'd silently hit api.openai.com. Handled here so we don't have to
            # hardcode every runtime.
            already_handled = {"ollama", "lmstudio", "vllm", "ds4", "sglang", "mlx"}
            if (
                base_url
                and provider not in already_handled
                and provider_def.category == ProviderCategory.LOCAL
                and provider_def.litellm_prefix == "openai/"
            ):
                clean_url = base_url.rstrip("/")
                os.environ["OPENAI_API_BASE"] = clean_url
                os.environ.setdefault("OPENAI_API_KEY", _local_dummy_api_key(provider))

        # Ensure API keys are set for cloud providers (LiteLLM reads from environment)
        sync_provider_env(provider_def)

        # Google - supports both GOOGLE_API_KEY and GEMINI_API_KEY
        if provider == "google":
            google_key = provider_api_key(provider_def)
            if google_key:
                # Ensure both are set for maximum compatibility
                os.environ["GOOGLE_API_KEY"] = google_key
                if not os.environ.get("GEMINI_API_KEY"):
                    os.environ["GEMINI_API_KEY"] = google_key

    def _apply_dynamic_provider(
        self, provider: str, request_kwargs: Dict[str, Any], model: str = ""
    ) -> None:
        """Set api_base/api_key for dynamic (per-request-routed) providers.

        Curated providers are unaffected unless they opt in via
        ``ProviderDef.dynamic``. Passing these per-request keeps the
        OpenAI-compatible routing isolated from the user's global OPENAI_* env.
        Provider-required headers (``ProviderDef.extra_headers``) are attached
        here too. Placeholders: ``{model}`` → request model id;
        ``{cli_version}`` → installed Grok CLI version (subscription proxy).
        """
        provider_def = _resolve_provider_def(provider)
        if provider_def is None or not provider_def.dynamic:
            return
        from ..dynamic import resolve_base_url

        base_url = resolve_base_url(provider_def)
        api_key = provider_api_key(provider_def)
        if provider_def.auth_mode == "subscription":
            if not api_key:
                raise ValueError(
                    f"{provider_def.name} requires its subscription credential; "
                    "general API-key fallback is disabled."
                )
            # The authenticated endpoint and credential must stay together.
            # Caller/global OpenAI settings cannot turn a plan into API billing.
            request_kwargs["api_base"] = base_url
            request_kwargs["api_key"] = api_key
        if base_url and "api_base" not in request_kwargs:
            request_kwargs["api_base"] = base_url
        if api_key and "api_key" not in request_kwargs:
            request_kwargs["api_key"] = api_key
        if provider_def.extra_headers and "extra_headers" not in request_kwargs:
            cli_version = ""
            if any("{cli_version}" in v for v in provider_def.extra_headers.values()):
                from ..grok_cli_auth import detect_cli_version

                cli_version = detect_cli_version()
            resolved: Dict[str, str] = {}
            for name, value in provider_def.extra_headers.items():
                out = value
                if "{model}" in out:
                    out = out.replace("{model}", model)
                if "{cli_version}" in out:
                    out = out.replace("{cli_version}", cli_version)
                resolved[name] = out
            request_kwargs["extra_headers"] = resolved

    def _studio_failure(self, provider: str, error_text: str) -> str | None:
        if provider == ZAI_PROVIDER:
            definition = PROVIDERS.get(provider)
            from ..dynamic import resolve_base_url

            base = resolve_base_url(definition) if definition else ""
            return explain_zai_failure(provider, error_text, base or "")
        if provider not in STUDIO_PROVIDERS:
            return None
        definition = PROVIDERS.get(provider)
        key = provider_api_key(definition) if definition else ""
        from ..dynamic import resolve_base_url

        base = resolve_base_url(definition) if definition else ""
        return explain_failure(provider, error_text, key or "", base or "")

    def _apply_model_studio_options(
        self, provider: str, model: str, level: Optional[str], request_kwargs: Dict[str, Any]
    ) -> None:
        if provider not in STUDIO_PROVIDERS:
            return
        if provider in METERED_PROVIDERS and is_plan_model(model.removeprefix("openai/")):
            raise ValueError(f"{model} is available through Token Plan, not metered Model Studio.")
        key = request_kwargs.get("api_key")
        base_url = request_kwargs.get("api_base")
        if not key or not base_url:
            variable = PROVIDERS[provider].env_vars[0]
            raise AuthenticationError(
                f"Set {variable} and use its Model Studio endpoint.",
                provider=provider,
                model=model,
                error_type="authentication",
            )
        if provider == TOKEN_PLAN_PROVIDER:
            validate_token_plan_route(base_url, key)
        else:
            validate_metered_route(base_url, key)
        options = thinking_options(model, level)
        if options:
            extra = dict(request_kwargs.get("extra_body") or {})
            # Explicit provider-specific tuning overrides the generic effort setting.
            if not {"reasoning_effort", "thinking_budget", "enable_thinking"}.intersection(extra):
                extra.update(options)
                request_kwargs["extra_body"] = extra
        effective_extra = request_kwargs.get("extra_body") or {}
        if "enable_thinking" in effective_extra:
            thinking = bool(effective_extra["enable_thinking"])
        elif effective_extra.get("reasoning_effort") or effective_extra.get("thinking_budget"):
            thinking = True
        else:
            thinking = bool(options.get("enable_thinking", True)) if options else False
        requested_max = request_kwargs.get("max_tokens")
        if requested_max is None:
            requested_max = request_kwargs.get("max_completion_tokens")
        limit = output_limit(model, thinking, requested_max)
        if limit is not None:
            request_kwargs.pop("max_tokens", None)
            request_kwargs["max_completion_tokens"] = limit
        cache_off = os.environ.get("SUPERQODE_DISABLE_PROMPT_CACHE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        if is_qwen4(model) and not cache_off:
            messages = request_kwargs.get("messages")
            if isinstance(messages, list) and mark_explicit_cache(messages):
                extra = dict(request_kwargs.get("extra_body") or {})
                extra.setdefault("prompt_cache_options", {"mode": "explicit", "ttl": "5m"})
                request_kwargs["extra_body"] = extra
        if request_kwargs.get("stream"):
            request_kwargs.setdefault("stream_options", {"include_usage": True})

    def _convert_messages(self, messages: List[Message]) -> List[Dict[str, Any]]:
        """Convert Message objects to LiteLLM format."""
        result = []
        for msg in messages:
            m = {"role": msg.role, "content": msg.content}
            if msg.name:
                m["name"] = msg.name
            if msg.tool_calls:
                m["tool_calls"] = self._normalize_tool_calls(msg.tool_calls)
            if msg.tool_call_id:
                m["tool_call_id"] = msg.tool_call_id
            if msg.reasoning_content:
                m["reasoning_content"] = msg.reasoning_content
            result.append(m)
        return result

    async def _load_doubleword_tariffs(self, provider: str) -> None:
        """Start a background price refresh. Never delays the request."""
        if provider != "doubleword":
            return
        from superqode.providers.doubleword import warm_tariffs

        definition = _resolve_provider_def(provider)
        if definition is None:
            return
        from ..dynamic import resolve_base_url

        key = _request_api_key(provider, definition) or ""
        warm_tariffs(key, resolve_base_url(definition) or definition.default_base_url or "")

    @staticmethod
    def _apply_doubleword_request(
        provider: str,
        model: str,
        request_kwargs: Dict[str, Any],
        reasoning_effort: Optional[str],
    ) -> None:
        if provider != "doubleword":
            return
        from superqode.providers.doubleword import shape_request

        shape_request(request_kwargs, model, reasoning_effort)

    @staticmethod
    def _apply_amazon_request(
        provider: str,
        model: str,
        request_kwargs: Dict[str, Any],
        reasoning_effort: Optional[str],
    ) -> None:
        if provider != "amazon":
            return
        from superqode.providers.amazon import shape_request

        shape_request(request_kwargs, model, reasoning_effort)

    # Providers whose standard chat/completions endpoint is OpenAI-compatible
    # even when their registry entry does not set dynamic=True.
    _DIRECT_OPENAI_BASE_URLS: Dict[str, tuple[tuple[str, ...], str]] = {
        "openai": (("OPENAI_API_BASE", "OPENAI_BASE_URL"), "https://api.openai.com/v1"),
        "openrouter": (("OPENROUTER_API_BASE",), "https://openrouter.ai/api/v1"),
        "deepseek": (("DEEPSEEK_API_BASE",), "https://api.deepseek.com/v1"),
    }

    def _resolve_fast_openai_base(
        self, provider: str, request_kwargs: Dict[str, Any]
    ) -> Optional[str]:
        api_base = request_kwargs.get("api_base")
        if isinstance(api_base, str) and api_base.startswith(("http://", "https://")):
            return api_base
        direct = self._DIRECT_OPENAI_BASE_URLS.get(provider)
        if direct is not None:
            env_names, default_url = direct
            for name in env_names:
                val = (os.environ.get(name) or "").strip()
                if val.startswith(("http://", "https://")):
                    return val
            return default_url
        return None

    def _can_use_fast_openai_http(
        self, provider: str, model: str, request_kwargs: Dict[str, Any]
    ) -> bool:
        """True when a direct persistent HTTPX call can bypass LiteLLM import/middleware."""
        from .openai_fast import fast_http_enabled

        if not fast_http_enabled():
            return False
        # Preserve unit tests that monkeypatch the gateway's LiteLLM hooks.
        if "_acompletion_with_retry" in self.__dict__ or "_get_litellm" in self.__dict__:
            return False
        if provider in self._LOCAL_SHAPED_PROVIDERS:
            return False
        if self._requires_openai_responses(provider, model):
            return False
        resolved_base = self._resolve_fast_openai_base(provider, request_kwargs)
        if not resolved_base:
            return False
        if provider in self._DIRECT_OPENAI_BASE_URLS:
            request_kwargs.setdefault("api_base", resolved_base)
            if provider == "openrouter":
                headers = dict(request_kwargs.get("extra_headers") or {})
                headers.setdefault("HTTP-Referer", "https://superqode.dev")
                headers.setdefault("X-Title", "SuperQode")
                request_kwargs["extra_headers"] = headers
            return True
        provider_def = _resolve_provider_def(provider)
        if provider_def is None or provider_def.litellm_prefix != "openai/":
            return False
        return True

    def _can_use_fast_anthropic_http(self, provider: str) -> bool:
        """True when ``anthropic`` can post directly to /v1/messages without LiteLLM."""
        from .openai_fast import fast_http_enabled

        if provider != "anthropic" or not fast_http_enabled():
            return False
        if "_acompletion_with_retry" in self.__dict__ or "_get_litellm" in self.__dict__:
            return False
        return True

    # Providers whose backends honor explicit prompt-cache markers.
    # The dict value is the field name to attach to a content block.
    # OpenAI native auto-caches without explicit markers, so it's not listed.
    _CACHE_PROVIDERS: Dict[str, str] = {
        "anthropic": "cache_control",
        "openrouter": "cache_control",
        "amazon": "cache_control",
        "amazon-bedrock": "cache_control",
        "bedrock": "cache_control",
        "vertex": "cache_control",
        "github-copilot": "copilot_cache_control",
        "doubleword": "cache_control",
    }

    def _apply_prompt_caching(
        self,
        message_dicts: List[Dict[str, Any]],
        provider: Optional[str],
        model: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Mark cache-eligible messages with provider-specific cache hints.

        Caching strategy: tag the first two
        system messages and the last two non-system messages so the long
        stable prefix (system + tools) and the immediate prior turn both
        cache cheaply across an agent loop's iterations.

        Skipped when:
        - ``SUPERQODE_DISABLE_PROMPT_CACHE`` is set in the environment.
        - The provider isn't known to honor cache markers (OpenAI auto-
          caches, Google/Gemini uses a separate ``cachedContent`` API, etc.).

        Idempotent: re-applying does not duplicate markers.
        """
        if not message_dicts or not provider:
            return message_dicts
        if os.environ.get("SUPERQODE_DISABLE_PROMPT_CACHE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            return message_dicts

        field = self._CACHE_PROVIDERS.get(provider)
        if not field:
            return message_dicts
        if provider == "doubleword":
            from superqode.providers.doubleword import cache_control_marker

            marker_value = cache_control_marker(model or "", message_dicts)
            if marker_value is None:
                return message_dicts
        else:
            marker_value = {"type": "ephemeral"}

        marker = {field: marker_value}

        system_idx = [i for i, m in enumerate(message_dicts) if m.get("role") == "system"][:2]
        # Doubleword bills explicit cache writes at 1.25x (5m) or 2.0x (1h).
        # Marking only the stable system prefix avoids paying a cache-write tax
        # on the changing tail every turn.
        if provider == "doubleword":
            targets = set(system_idx)
        else:
            non_system_idx = [i for i, m in enumerate(message_dicts) if m.get("role") != "system"][
                -2:
            ]
            targets = set(system_idx + non_system_idx)

        out: List[Dict[str, Any]] = []
        for i, m in enumerate(message_dicts):
            if i not in targets:
                out.append(m)
                continue
            out.append(self._mark_with_cache(m, field, marker[field]))
        return out

    @staticmethod
    def _mark_with_cache(msg: Dict[str, Any], field: str, value: Dict[str, Any]) -> Dict[str, Any]:
        """Tag the last text block of ``msg`` with ``{field: value}``.

        Converts string content to a one-block list so providers that
        require structured content (Anthropic, Bedrock) parse it correctly.
        Returns a new message  -  callers must not mutate the original.
        """
        content = msg.get("content")
        if isinstance(content, str):
            if not content:
                return msg
            blocks = [{"type": "text", "text": content, field: value}]
        elif isinstance(content, list) and content:
            blocks = list(content)
            last = blocks[-1]
            if isinstance(last, dict) and last.get("type") == "text":
                if field in last and last[field] == value:
                    return msg  # already marked  -  idempotent
                blocks[-1] = {**last, field: value}
            else:
                return msg
        else:
            return msg
        return {**msg, "content": blocks}

    # Provider-neutral reasoning effort levels. The names follow OpenAI's
    # o-series convention so users don't have to learn a new vocabulary per
    # backend.
    _REASONING_LEVELS = ("off", "low", "medium", "high", "max")
    _HF_GLM52_THINKING_PROVIDERS = {"zai-org", "novita", "together"}
    _HF_GLM52_REASONING_EFFORT_PROVIDERS = {"fireworks-ai", "deepinfra"}

    # Per-level thinking budgets for Anthropic-shape APIs (Claude
    # extended thinking). Values mirror what Anthropic publishes for Claude.
    # ``max`` is intentionally just below the 32k ceiling to leave room
    # for the response itself. DS4 instead uses its native
    # ``reasoning_effort`` field (names or numeric 1..100 on V4.1), because
    # ds4-server ignores ``budget_tokens``.
    _THINKING_BUDGETS = {
        "low": 1024,
        "medium": 4096,
        "high": 16000,
        "max": 31999,
    }

    def _resolve_reasoning_effort(
        self,
        provider: str,
        model: str,
        level: Optional[str],
    ) -> Dict[str, Any]:
        """Map a neutral ``reasoning_effort`` level to provider-specific kwargs.

        Returns a dict that callers can ``request_kwargs.update(...)`` into
        their LiteLLM call. Empty dict means "no special reasoning config
        needed for this provider/level combo".

        Strategy per provider:

        - **Anthropic** (Claude extended thinking)  -  emits a top-level
          ``thinking={"type": "enabled", "budget_tokens": N}``. Caller
          must also send ``max_tokens > budget_tokens``.
        - **DS4**  -  emits DS4's native ``reasoning_effort`` field
          (``low``/``medium``/``high``/``max``; V4.1 maps these to numeric
          effort levels) or ``thinking={"type":"disabled"}`` for ``off``.
          The dedicated DS4 path keeps its own env override via
          ``SUPERQODE_DS4_THINKING`` so it continues to work session-wide.
        - **OpenAI** (o1, o3, GPT-5 family)  -  emits ``reasoning_effort``
          as a top-level kwarg with values ``low|medium|high`` (no
          ``max``). We collapse ``max`` to ``high`` since OpenAI doesn't
          expose a deeper tier through this field.
        - **OpenRouter**  -  passes the same field through to whichever
          backend it's routing to; OpenRouter normalizes it.
        - **Others**  -  no native concept; silently dropped. Better than
          erroring, since users may share one ``reasoning_effort=high``
          across a multi-provider workflow.
        """
        if not level:
            return {}
        level = level.strip().lower()
        if provider == "ollama" and (model or "").lower().split("/")[-1].startswith("qwen4"):
            if level not in {"off", "low", "high", "xhigh", "max"}:
                raise ValueError("Qwen4 supports off, low, high, or max (xhigh) thinking")
            return {"think": False if level == "off" else "xhigh" if level == "max" else level}
        if level not in self._REASONING_LEVELS:
            return {}

        hf_glm52 = self._resolve_hf_glm52_reasoning_effort(provider, model, level)
        if hf_glm52 is not None:
            return hf_glm52

        if provider == "zai":
            return zai_reasoning_options(model, level)

        if provider == "ollama":
            # Keep the caller's level. LiteLLM turns "off" into think=false and
            # low/medium/high into think=true for the Ollama chat API.
            # Passing "max" unchanged would also become think=false.
            return {"reasoning_effort": "high" if level == "max" else level}

        if provider == "moonshot" and (model or "").lower().split("/")[-1] == "kimi-k3":
            # K3's pay-as-you-go API currently exposes only max effort and
            # always has thinking enabled. Collapse the provider-neutral
            # effort vocabulary to the one value the endpoint accepts.
            return {"reasoning_effort": "max"}

        if provider in {"doubleword", "amazon"}:
            # Ergo treats every level except none as its one fixed reasoning mode.
            # none is the only value that turns thinking off.
            return {"reasoning_effort": "none" if level == "off" else level}

        if provider == "ds4":
            if level == "off":
                return {"thinking": {"type": "disabled"}}
            return {"reasoning_effort": level}

        model_lower = (model or "").lower()
        if self._requires_openai_responses(provider, model):
            return {"reasoning_effort": "low" if level == "off" else level}
        is_anthropic_shape = provider == "anthropic" or "deepseek-v4" in model_lower
        if level == "off":
            if is_anthropic_shape:
                return {"thinking": {"type": "disabled"}}
            return {}
        if is_anthropic_shape:
            return {
                "thinking": {
                    "type": "enabled",
                    "budget_tokens": self._THINKING_BUDGETS[level],
                }
            }
        if provider in {"openai", "openrouter"}:
            # o-series/GPT-5 doesn't expose a "max" tier on this field.
            return {"reasoning_effort": "high" if level == "max" else level}
        return {}

    @staticmethod
    def _apply_zai_request_shaping(
        provider: str,
        model: str,
        request_kwargs: Dict[str, Any],
    ) -> None:
        """Enable preserved thinking by default for GLM-5.3 family models on Z.AI."""
        if provider != ZAI_PROVIDER or not is_forced_thinking_model(model):
            return
        extra_body = dict(request_kwargs.get("extra_body") or {})
        thinking = extra_body.get("thinking")
        if not isinstance(thinking, dict):
            extra_body["thinking"] = {"type": "enabled", "clear_thinking": False}
        else:
            updated = dict(thinking)
            if updated.get("type") == "disabled":
                updated["type"] = "enabled"
            updated.setdefault("clear_thinking", False)
            extra_body["thinking"] = updated
        request_kwargs["extra_body"] = extra_body

    @staticmethod
    def _apply_zai_stream_shaping(
        provider: str,
        request_kwargs: Dict[str, Any],
        *,
        has_tools: bool,
    ) -> None:
        """Enable Z.AI's streamed function-call deltas when tools are present."""
        if provider != "zai" or not has_tools:
            return
        extra_body = dict(request_kwargs.get("extra_body") or {})
        extra_body.setdefault("tool_stream", True)
        request_kwargs["extra_body"] = extra_body

    @staticmethod
    def _apply_kimi_k3_request_shaping(
        provider: str,
        model: str,
        request_kwargs: Dict[str, Any],
    ) -> None:
        """Apply the fixed sampling contract of Moonshot's Kimi K3 and Kimi Code APIs."""
        if provider != "moonshot":
            return
        model_name = (model or "").lower().split("/")[-1]
        if model_name in {"kimi-k2.7-code", "kimi-k2.7-code-highspeed"}:
            # Moonshot's Kimi 2.7 Code endpoints reject temperatures other than 1.
            if (
                request_kwargs.get("temperature") is not None
                and request_kwargs.get("temperature") != 1
            ):
                request_kwargs["temperature"] = 1.0
            return
        if model_name != "kimi-k3":
            return

        for key in ("temperature", "top_p", "n", "presence_penalty", "frequency_penalty"):
            request_kwargs.pop(key, None)

        if "max_tokens" in request_kwargs:
            request_kwargs.setdefault("max_completion_tokens", request_kwargs.pop("max_tokens"))

    def _resolve_hf_glm52_reasoning_effort(
        self,
        provider: str,
        model: str,
        level: str,
    ) -> Optional[Dict[str, Any]]:
        """Map GLM-5.2 over HF Inference Providers to route-specific knobs."""
        if provider != "huggingface":
            return None

        base_model, hf_provider = split_hf_provider_suffix(model)
        if base_model.lower() != "zai-org/glm-5.2":
            return None
        if not hf_provider:
            return {}

        if hf_provider in self._HF_GLM52_REASONING_EFFORT_PROVIDERS:
            effort = "none" if level == "off" else level
            if hf_provider == "deepinfra" and effort == "max":
                effort = "xhigh"
            return {"reasoning_effort": effort}

        if hf_provider in self._HF_GLM52_THINKING_PROVIDERS:
            if level == "off":
                return {"extra_body": {"thinking": {"type": "disabled"}}}
            return {
                "extra_body": {"thinking": {"type": "enabled", "clear_thinking": False}},
                "reasoning_effort": level,
            }

        return {}

    # Structured-output mode. Two values are supported:
    # - ``json``     -  request a JSON object back (response_format=json_object
    #                 for OpenAI, equivalent on others where available).
    # - ``tool_use``  -  force a single tool call whose arguments are the
    #                  structured output. Works everywhere with tool calling.
    # ``auto`` (the default) means "let the gateway decide"  -  currently
    # behaves as if unset, leaving the request shape untouched.
    _STRUCTURED_OUTPUT_MODES = ("json", "tool_use", "auto")

    def _resolve_structured_output_mode(
        self,
        provider: str,
        mode: Optional[str],
        has_response_schema: bool,
    ) -> Dict[str, Any]:
        """Translate a neutral structured-output mode to provider kwargs.

        ``has_response_schema`` is informational  -  when ``True`` we know
        the caller has a JSON Schema to constrain output, so on providers
        that support strict schema mode (OpenAI) we can opt in.
        """
        if not mode:
            return {}
        mode = mode.strip().lower()
        if mode not in self._STRUCTURED_OUTPUT_MODES or mode == "auto":
            return {}

        if mode == "json":
            if provider in {"openai", "openrouter", "azure", "groq"}:
                return {"response_format": {"type": "json_object"}}
            # Anthropic/Bedrock/Vertex don't expose a json mode flag  -
            # the agent loop is responsible for the prompt-level "respond
            # with JSON" instruction in that case.
            return {}
        # ``tool_use`` is a request-shape concern handled by the caller
        # (they bind a single tool and set tool_choice). Nothing for the
        # gateway to add as a generic kwarg, but we return the marker so
        # higher layers can detect it.
        return {"_structured_output_mode": "tool_use"}

    # Providers whose backends benefit from local-model request shaping
    # (Ollama-style options, keep_alive, num_ctx). MLX uses the temp-clamp
    # piece of this; the Ollama-specific knobs (keep_alive, num_ctx) are
    # gated on provider == "ollama" inside the shaper itself.
    _LOCAL_SHAPED_PROVIDERS = {"ollama", "mlx", "lmstudio", "vllm", "sglang", "tgi", "llamacpp"}

    # Models whose default Ollama context window is too small (4096) for a
    # coding agent's system + tools prefix. The override is conservative  -
    # we cap at what the underlying model actually supports so we don't
    # silently exceed limits and force Ollama into truncation.
    def _ollama_num_ctx_for(self, model: str) -> int:
        """Use the chosen per-model contract, never a model-family maximum."""
        from superqode.local.context_contract import requested_context

        return requested_context("ollama", model)

    async def _guard_local_request(self, messages, model, provider, max_tokens, tools, kwargs):
        if provider not in {"ollama", "lmstudio"}:
            return messages, max_tokens
        from superqode.local.context_contract import effective_context, guard_request, output_limit
        from superqode.providers.local.context_probe import (
            probe_base_url,
            resolve_local_context_window,
        )

        base = kwargs.get("api_base") or kwargs.get("base_url")
        if base:
            loaded = await probe_base_url(
                base.rstrip("/").removesuffix("/v1"), model, provider=provider
            )
        else:
            loaded = await resolve_local_context_window(provider, model)
        window = effective_context(provider, model, loaded[0] if loaded else None)
        explicit = kwargs.get("num_ctx") or (kwargs.get("options") or {}).get("num_ctx")
        if type(explicit) is int and explicit >= 512:
            window = min(window, explicit)
        from superqode.local.execution import annotate

        annotate(context=window, context_source=loaded[1] if loaded else "configured/fallback")
        kept, output = guard_request(
            self._convert_messages(messages),
            self._convert_tools(tools) if tools else None,
            window,
            min(max_tokens or output_limit(provider, model), output_limit(provider, model)),
        )
        if len(kept) < len(messages):
            import logging

            logging.getLogger(__name__).warning(
                "Trimmed %d older messages to fit local context %d",
                len(messages) - len(kept),
                window,
            )
        if provider == "ollama":
            kwargs["num_ctx"] = window
        return [messages[i] for i in kept], output

    def _apply_local_request_shaping(
        self,
        provider: str,
        model: str,
        request_kwargs: Dict[str, Any],
        has_tools: bool,
    ) -> None:
        """Tune request params for local-model backends in place.

        Ollama-specific:
        - ``num_ctx``  -  see ``_ollama_num_ctx_for``.
        - ``keep_alive``  -  use an explicit caller/environment value when
          supplied; otherwise retain the server's memory residency policy.
        - Clamp temperature to ≤0.2 when tools are in play; small local
          models lose tool-call discipline at higher temperatures.

        Mirrors what users would otherwise have to hand-tune via the Ollama
        Modelfile. Set ``SUPERQODE_DISABLE_LOCAL_SHAPING=1`` to opt out.
        """
        if provider not in self._LOCAL_SHAPED_PROVIDERS:
            return
        if provider == "ollama":
            # Serialization stays correct even when automatic tuning is off.
            # LiteLLM creates the wire-level options object from flat kwargs.
            options = dict(request_kwargs.pop("options", None) or {})
            for key, value in options.items():
                request_kwargs.setdefault(key, value)
        if os.environ.get("SUPERQODE_DISABLE_LOCAL_SHAPING", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }:
            return

        if has_tools:
            cur_temp = request_kwargs.get("temperature")
            if cur_temp is None or cur_temp > 0.2:
                request_kwargs["temperature"] = 0.2

        if provider == "ollama":
            keep_alive = os.environ.get("SUPERQODE_OLLAMA_KEEP_ALIVE", "").strip()
            # LiteLLM forwards unknown kwargs into Ollama's "options" payload.
            if keep_alive:
                request_kwargs.setdefault("keep_alive", keep_alive)
            request_kwargs.setdefault("num_ctx", self._ollama_num_ctx_for(model))
            # Qwen and other local models think before the first visible token.
            # A greeting then sits on a blank screen for minutes. LiteLLM maps
            # reasoning_effort "off" to Ollama's think=false. An explicit effort
            # from the caller is left alone.
            if "think" not in request_kwargs:
                request_kwargs.setdefault("reasoning_effort", "off")

    # Patterns the in-band extractor recognizes. Order matters: try the
    # most specific (XML-style tag) first to avoid greedy code-fence matches
    # swallowing tagged blocks.
    _INLINE_TOOL_PATTERNS: List[Tuple[str, str]] = [
        # Qwen / Hermes style
        ("xml", r"<tool_call>\s*(\{.*?\})\s*</tool_call>"),
        # ```tool_call ... ``` or ```json ... ``` code fences
        ("fence", r"```(?:tool_call|json|tool)\s*\n?(\{.*?\})\s*```"),
        # Llama 3.x / Qwen3 function-call style: bare JSON object with a
        # ``name`` (or ``function_name``) field and ``parameters``/``arguments``.
        # Constrained to ``name``-shaped keys so we don't grab arbitrary JSON
        # the model cited in prose (e.g. example payloads in an explanation).
        (
            "bare",
            r'^\s*(\{\s*"(?:function_name|name)"\s*:\s*"[^"]+"\s*,\s*"(?:parameters|arguments)"\s*:\s*\{.*?\}\s*\})\s*$',
        ),
    ]

    def _extract_inline_tool_calls(
        self, content: str
    ) -> Tuple[str, Optional[List[Dict[str, Any]]]]:
        """Pull tool calls out of plain content emitted by local models.

        Many open-weight models (Qwen 2.5, Llama 3.x, Hermes) emit tool
        calls inline as text instead of through the OpenAI-style
        ``tool_calls`` channel  -  either as ``<tool_call>{...}</tool_call>``
        or inside a fenced code block. LiteLLM passes those through as
        normal content; the agent loop then sees zero tool calls and the
        model appears to "narrate without acting".

        This shim recognizes those patterns, lifts them into proper
        ``tool_calls`` dicts, and returns the stripped content. Returns
        ``(content, None)`` if no patterns match  -  safe to call on any
        response.
        """
        import re

        if not content or "{" not in content:
            return content, None

        extracted: List[Dict[str, Any]] = []
        stripped = content
        for kind, pattern in self._INLINE_TOOL_PATTERNS:
            flags = re.DOTALL | (re.MULTILINE if kind == "bare" else 0)
            for match in re.finditer(pattern, stripped, flags):
                raw = match.group(1)
                try:
                    parsed = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if not isinstance(parsed, dict):
                    continue
                name = parsed.get("name") or parsed.get("function_name")
                if not name or not isinstance(name, str):
                    continue
                args = parsed.get("arguments")
                if args is None:
                    args = parsed.get("parameters") or {}
                # Normalize arguments to a JSON string (OpenAI's tool_calls
                # contract  -  agent loop json.loads it back).
                if isinstance(args, (dict, list)):
                    args_str = json.dumps(args)
                else:
                    args_str = str(args) if args else "{}"
                extracted.append(
                    {
                        "id": f"extracted_{len(extracted)}",
                        "type": "function",
                        "function": {"name": name, "arguments": args_str},
                    }
                )
            if extracted:
                # Strip the matched substrings so the content shown to the
                # user doesn't double up with the tool-call invocation.
                stripped = re.sub(pattern, "", stripped, flags=flags).strip()
                break  # one pattern is enough  -  don't re-scan the residue

        return stripped, (extracted or None)

    def _convert_tools(
        self, tools: Optional[List[ToolDefinition]]
    ) -> Optional[List[Dict[str, Any]]]:
        """Convert ToolDefinition objects to LiteLLM format."""
        if not tools:
            return None
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in tools
        ]

    def _normalize_tool_calls(self, tool_calls: Any) -> Optional[List[Dict[str, Any]]]:
        """Normalize tool calls from LiteLLM to dictionaries.

        Handles both dict format and object format (ChatCompletionDeltaToolCall, etc.).
        This is necessary because different LiteLLM providers return tool calls in different formats.
        """
        if not tool_calls:
            return None

        if isinstance(tool_calls, list):
            normalized = []
            for tc in tool_calls:
                if isinstance(tc, dict):
                    # Already a dict - ensure the required OpenAI "type" field so
                    # strict parsers (llama.cpp) accept it on the next turn.
                    if "function" in tc and not tc.get("type"):
                        tc = {**tc, "type": "function"}
                    normalized.append(tc)
                else:
                    # Object format (e.g., ChatCompletionDeltaToolCall) - convert to dict
                    tc_dict: Dict[str, Any] = {"type": getattr(tc, "type", None) or "function"}

                    # Extract id if present. Continuation deltas carry the
                    # attribute set to None; omit the key rather than sending
                    # a null id back to the provider on the next turn.
                    call_id = getattr(tc, "id", None)
                    if call_id is None:
                        call_id = getattr(tc, "tool_call_id", None)
                    if call_id is not None:
                        tc_dict["id"] = call_id

                    # Streamed deltas carry the position of the call they belong
                    # to. It is the only key tying an arguments fragment back to
                    # the call that opened it, so it has to survive normalization.
                    index = getattr(tc, "index", None)
                    if index is not None:
                        tc_dict["index"] = index

                    # Extract function info
                    if hasattr(tc, "function"):
                        func = getattr(tc, "function")
                        if isinstance(func, dict):
                            tc_dict["function"] = func
                        else:
                            # Function object - extract fields. A streamed
                            # continuation delta *has* these attributes and
                            # holds None in them, so hasattr() passes and the
                            # getattr default never fires. Omit the key instead
                            # of writing null: strict parsers (llama.cpp) reject
                            # a null name, and consumers already default a
                            # missing key to "{}".
                            func_dict = {}
                            name = getattr(func, "name", None)
                            if name is not None:
                                func_dict["name"] = name
                            arguments = getattr(func, "arguments", None)
                            if arguments is None:
                                arguments = getattr(func, "argument", None)
                            if arguments is not None:
                                func_dict["arguments"] = arguments
                            tc_dict["function"] = func_dict
                    elif hasattr(tc, "name") or hasattr(tc, "function_name"):
                        # Tool call might have name directly
                        func_dict = {
                            "name": getattr(tc, "name", None) or getattr(tc, "function_name", ""),
                            "arguments": getattr(tc, "arguments", None)
                            or getattr(tc, "args", "{}")
                            or "{}",
                        }
                        tc_dict["function"] = func_dict

                    # If we couldn't extract anything useful, skip it
                    if not tc_dict or "function" not in tc_dict:
                        continue

                    normalized.append(tc_dict)
            return normalized if normalized else None

        # Single tool call (not a list) - wrap in list and process
        if isinstance(tool_calls, dict):
            return [tool_calls]
        else:
            # Object format - normalize it by wrapping in list
            result = self._normalize_tool_calls([tool_calls])
            return result

    def _handle_litellm_error(self, e: Exception, provider: str, model: str) -> None:
        """Convert LiteLLM exceptions to gateway errors."""
        litellm = self._get_litellm()
        error_msg = str(e)

        # Get provider info for helpful error messages
        provider_def = PROVIDERS.get(provider)
        docs_url = provider_def.docs_url if provider_def else ""
        env_vars = provider_def.env_vars if provider_def else []

        # Check for specific error types
        if isinstance(e, litellm.AuthenticationError):
            explained = self._studio_failure(provider, error_msg)
            env_hint = f"Set {' or '.join(env_vars)}" if env_vars else ""
            raise AuthenticationError(
                explained
                or (
                    f"Invalid API key for provider '{provider}'. {env_hint}. "
                    f"Get your key at: {docs_url}"
                ),
                provider=provider,
                model=model,
                error_type="authentication",
            ) from e

        permission_denied = getattr(litellm, "PermissionDeniedError", None)
        if permission_denied is not None and isinstance(e, permission_denied):
            explained = self._studio_failure(provider, error_msg)
            raise AuthenticationError(
                explained or f"Access denied for '{provider}/{model}': {error_msg}",
                provider=provider,
                model=model,
                error_type="permission_denied",
                status_code=403,
            ) from e

        if isinstance(e, litellm.RateLimitError):
            explained = self._studio_failure(provider, error_msg)
            quota_code = self._quota_error_code(e)
            if explained:
                message = explained
            elif quota_code:
                message = (
                    f"API quota blocked '{provider}' ({quota_code}). "
                    f"{self._QUOTA_ERROR_HINTS[quota_code]} Retrying will not restore access."
                )
            else:
                message = (
                    f"Rate limit reached for '{provider}/{model}'. "
                    "Wait before retrying and check this model's API request/token limits."
                )
            raise RateLimitError(
                message,
                provider=provider,
                model=model,
                error_type=quota_code or "rate_limit",
                status_code=429,
            ) from e

        if isinstance(e, litellm.NotFoundError):
            example_models = provider_def.example_models if provider_def else []
            models_hint = (
                f"Available models: {', '.join(example_models[:5])}" if example_models else ""
            )
            raise ModelNotFoundError(
                f"Model '{model}' not found for provider '{provider}'. {models_hint}",
                provider=provider,
                model=model,
                error_type="model_not_found",
            ) from e

        if isinstance(e, litellm.BadRequestError):
            explained = self._studio_failure(provider, error_msg)
            raise InvalidRequestError(
                explained or f"Invalid request to '{provider}': {error_msg}",
                provider=provider,
                model=model,
                error_type="invalid_request",
            ) from e

        # Generic error
        raise GatewayError(
            f"Error calling '{provider}/{model}': {error_msg}",
            provider=provider,
            model=model,
        ) from e

    async def _mlx_chat_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """MLX chat completion.

        Primary path is the in-process engine (``mlx_lm`` via a worker), where
        SuperQode owns tool-call parsing  -  no ``mlx_lm.server`` and no reliance
        on its tool parser. Falls back to the HTTP server path when the engine
        is unavailable (mlx_lm not installed, worker error) or explicitly
        disabled via ``SUPERQODE_MLX_INPROCESS=0``.
        """
        use_inprocess = os.environ.get("SUPERQODE_MLX_INPROCESS", "1").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        if use_inprocess:
            try:
                return await self._mlx_inprocess_chat_completion(
                    messages, model, temperature, max_tokens, tools, tool_choice, **dict(kwargs)
                )
            except Exception as exc:  # noqa: BLE001 - fall back to the HTTP server path
                logger.info("MLX in-process engine unavailable (%s); falling back to server", exc)
        return await self._mlx_http_chat_completion(
            messages, model, temperature, max_tokens, tools, tool_choice, **kwargs
        )

    async def _mlx_inprocess_chat_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Run MLX generation in-process and parse tool calls ourselves."""
        import asyncio

        from ..local.mlx_engine import get_mlx_engine
        from ..local.mlx_tools import parse_tool_calls, resolve_format

        budget_for_credit: Optional[TaskTokenBudget] = kwargs.pop("task_budget", None)
        fmt = resolve_format(model, kwargs.get("tool_call_format"))

        oai_messages = self._convert_messages(messages)
        converted_tools = self._convert_tools(tools) if tools else None

        engine = get_mlx_engine()
        result = await asyncio.to_thread(
            engine.generate,
            model=model,
            messages=oai_messages,
            tools=converted_tools,
            max_tokens=max_tokens or 2048,
            temperature=temperature,
        )

        content, tool_calls = parse_tool_calls(result.text, fmt)

        usage = None
        total = result.usage.get("total_tokens") if result.usage else None
        if total:
            usage = Usage(
                prompt_tokens=result.usage.get("prompt_tokens") or 0,
                completion_tokens=result.usage.get("completion_tokens") or 0,
                total_tokens=total,
            )
            if budget_for_credit is not None:
                budget_for_credit.credit(total)

        return GatewayResponse(
            content=content,
            role="assistant",
            finish_reason="tool_calls" if tool_calls else "stop",
            usage=usage,
            model=model,
            provider="mlx",
            tool_calls=tool_calls or None,
            raw_response={"text": result.text, "backend": result.backend},
        )

    async def _mlx_http_chat_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Handle MLX chat completion via the mlx_lm.server HTTP API (fallback)."""
        from ..local.mlx import MLXClient

        client = MLXClient()

        # Convert messages to OpenAI format
        openai_messages = []
        for msg in messages:
            openai_msg = {"role": msg.role, "content": msg.content}
            if msg.name:
                openai_msg["name"] = msg.name
            if msg.tool_calls:
                openai_msg["tool_calls"] = msg.tool_calls
            if msg.tool_call_id:
                openai_msg["tool_call_id"] = msg.tool_call_id
            openai_messages.append(openai_msg)

        # Build request
        request_data = {
            "model": model,
            "messages": openai_messages,
        }

        if temperature is not None:
            request_data["temperature"] = temperature
        if max_tokens is not None:
            request_data["max_tokens"] = max_tokens
        if tools:
            request_data["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_data["tool_choice"] = tool_choice

        # MLX doesn't honor reasoning/structured-output natively; strip
        # so the markers don't leak into the wire payload.
        kwargs.pop("reasoning_effort", None)
        kwargs.pop("structured_output_mode", None)
        budget_for_credit: Optional[TaskTokenBudget] = kwargs.pop("task_budget", None)

        # Same shaping the LiteLLM path applies for Ollama-family locals:
        # clamp temperature when tools are present so the small MLX model
        # doesn't dribble out half-formed tool JSON.
        self._apply_local_request_shaping("mlx", model, request_data, bool(tools))

        try:
            # Make direct request to MLX server (MLX models can be slow)
            response_data = await client._async_request(
                "POST", "/v1/chat/completions", request_data, timeout=300.0
            )

            # Extract response
            choice = response_data["choices"][0]
            message = choice["message"]

            # Build usage info
            usage_data = response_data.get("usage", {})
            usage = None
            if usage_data:
                usage = Usage(
                    prompt_tokens=usage_data.get("prompt_tokens", 0),
                    completion_tokens=usage_data.get("completion_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0),
                    cached_tokens=_extract_cached_tokens(usage_data),
                )
                if budget_for_credit is not None:
                    budget_for_credit.credit(usage.total_tokens)

            # Clean up MLX response content - remove special tokens that might confuse users
            content = message.get("content", "")
            if content:
                # Some MLX models return content with special tokens like <|channel|>, <|message|>, etc.
                # Clean these up for better user experience
                content = (
                    content.replace("<|channel|>", "")
                    .replace("<|message|>", "")
                    .replace("<|end|>", "")
                    .replace("<|start|>", "")
                )
                content = content.replace(
                    "assistant", ""
                ).strip()  # Remove duplicate assistant markers

            # Normalize native tool_calls and, failing that, scan the
            # content for in-band tool calls (Gemma/Llama don't emit
            # OpenAI-shaped tool_calls reliably under MLX).
            tool_calls = self._normalize_tool_calls(message.get("tool_calls"))
            if not tool_calls and isinstance(content, str) and content:
                stripped, extracted = self._extract_inline_tool_calls(content)
                if extracted:
                    tool_calls = extracted
                    content = stripped

            return GatewayResponse(
                content=content,
                role=message.get("role", "assistant"),
                finish_reason=choice.get("finish_reason"),
                usage=usage,
                model=response_data.get("model", model),
                provider="mlx",
                tool_calls=tool_calls,
                raw_response=response_data,
            )

        except Exception as e:
            # Provide more specific MLX error messages
            error_msg = str(e)
            if "broadcast_shapes" in error_msg or "cannot be broadcast" in error_msg:
                raise GatewayError(
                    f"MLX server encountered a KV cache conflict (concurrent request issue).\n\n"
                    f"This happens when multiple requests are sent to the MLX server simultaneously.\n"
                    f"MLX servers can only handle one request at a time to avoid memory conflicts.\n\n"
                    f"To fix:\n"
                    f"1. Wait for any running requests to complete\n"
                    f"2. superqode providers mlx list - Check server status\n"
                    f"3. If server crashed: superqode providers mlx server --model {model} - Restart server\n"
                    f"4. Try your request again with only one active session\n\n"
                    f"MLX Tip: Each model needs its own server instance for concurrent use",
                    provider="mlx",
                    model=model,
                ) from e
            elif "Expecting value" in error_msg or "Invalid JSON" in error_msg:
                raise GatewayError(
                    f"MLX server returned invalid response.\n\n"
                    f"This usually means the MLX server crashed or is in an error state.\n\n"
                    f"To fix:\n"
                    f"1. superqode providers mlx list - Check if server is running\n"
                    f"2. If not running: superqode providers mlx server --model {model} - Start server\n"
                    f"3. Wait 1-2 minutes for large models to load\n"
                    f"4. Try again",
                    provider="mlx",
                    model=model,
                ) from e
            elif "Connection refused" in error_msg:
                raise GatewayError(
                    f"Cannot connect to MLX server at http://localhost:8080.\n\n"
                    f"MLX server is not running. To fix:\n\n"
                    f"1. superqode providers mlx setup - Complete setup guide\n"
                    f"2. superqode providers mlx server --model {model} - Get server command\n"
                    f"3. Run the server command in a separate terminal\n"
                    f"4. Try connecting again",
                    provider="mlx",
                    model=model,
                ) from e
            elif "Connection timed out" in error_msg or "timeout" in error_msg.lower():
                raise GatewayError(
                    f"MLX server timed out. Large MLX models (like {model}) can take 1-2 minutes for first response.\n\n"
                    f"Please wait and try again. If this persists:\n"
                    f"1. Check server is still running: superqode providers mlx list\n"
                    f"2. Try a smaller model for testing\n"
                    f"3. Restart the server if needed",
                    provider="mlx",
                    model=model,
                ) from e
            else:
                # Convert to gateway error
                self._handle_litellm_error(e, "mlx", model)

    async def _lmstudio_chat_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Handle LM Studio chat completion directly to control endpoint."""
        import aiohttp
        from ..registry import PROVIDERS

        # Get LM Studio base URL
        provider_def = PROVIDERS.get("lmstudio")
        base_url = provider_def.default_base_url if provider_def else "http://localhost:1234"
        if provider_def and provider_def.base_url_env:
            base_url = os.environ.get(provider_def.base_url_env, base_url)

        # LM Studio typically serves at /v1/chat/completions
        url = f"{base_url.rstrip('/')}/v1/chat/completions"

        # Convert messages to OpenAI format
        openai_messages = []
        for msg in messages:
            openai_msg = {"role": msg.role, "content": msg.content}
            if msg.name:
                openai_msg["name"] = msg.name
            if msg.tool_calls:
                openai_msg["tool_calls"] = msg.tool_calls
            if msg.tool_call_id:
                openai_msg["tool_call_id"] = msg.tool_call_id
            openai_messages.append(openai_msg)

        # Build request
        request_data = {
            "model": model,
            "messages": openai_messages,
        }

        if temperature is not None:
            request_data["temperature"] = temperature
        if max_tokens is not None:
            request_data["max_tokens"] = max_tokens
        if tools:
            request_data["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_data["tool_choice"] = tool_choice

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_local_dummy_api_key('lmstudio')}",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=request_data,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=120.0),
                ) as response:
                    response_data = await response.json()

                    # Extract response
                    choice = response_data["choices"][0]
                    message = choice["message"]

                    # Build usage info
                    usage_data = response_data.get("usage", {})
                    usage = None
                    if usage_data:
                        usage = Usage(
                            prompt_tokens=usage_data.get("prompt_tokens", 0),
                            completion_tokens=usage_data.get("completion_tokens", 0),
                            total_tokens=usage_data.get("total_tokens", 0),
                        )

                    return GatewayResponse(
                        content=message.get("content", ""),
                        role=message.get("role", "assistant"),
                        finish_reason=choice.get("finish_reason"),
                        usage=usage,
                        model=response_data.get("model", model),
                        provider="lmstudio",
                        tool_calls=message.get("tool_calls"),
                        raw_response=response_data,
                    )

        except aiohttp.ClientError as e:
            if "Connection refused" in str(e):
                raise GatewayError(
                    f"Cannot connect to LM Studio server at {base_url}.\n\n"
                    f"LM Studio server is not running. To fix:\n\n"
                    f"1. [cyan]superqode local install lmstudio[/cyan] (if lms is missing)\n"
                    f"2. [cyan]superqode local serve lmstudio[/cyan] (or open the desktop app)\n"
                    f"3. [cyan]Load a model with lms get / lms load[/cyan]\n"
                    f"4. Try connecting again",
                    provider="lmstudio",
                    model=model,
                ) from e
            else:
                raise GatewayError(
                    f"LM Studio request failed: {str(e)}",
                    provider="lmstudio",
                    model=model,
                ) from e
        except Exception as e:
            raise GatewayError(
                f"LM Studio error: {str(e)}",
                provider="lmstudio",
                model=model,
            ) from e

    def _ds4_thinking_config(self) -> Optional[Dict[str, Any]]:
        """Resolve DS4's native reasoning request fields from env.

        ``SUPERQODE_DS4_THINKING`` controls reasoning effort for DS4's
        Anthropic-compatible ``/v1/messages`` endpoint:

        - ``off`` / ``disabled`` / ``none`` / ``0`` / ``false`` →
          ``{"thinking": {"type": "disabled"}}``.
        - ``low`` / ``medium`` / ``high`` / ``max`` → native
          ``{"reasoning_effort": level}``; ``max`` requests DS4's Think Max
          (which requires ``--ctx >= 393216``, otherwise DS4 falls back to
          high effort).
        - numeric ``1``..``100`` → V4.1 numeric effort level.
        - unset / ``auto`` / ``default`` → return ``None`` so DS4's own
          default applies (thinking enabled, normal regime).

        Returns ``None`` to mean "don't send a reasoning field at all", which
        keeps the rendered prefix stable for sessions that don't pin a level.
        """
        mode = os.getenv("SUPERQODE_DS4_THINKING", "").strip().lower()
        if not mode or mode in {"auto", "default"}:
            return None
        if mode in {"off", "disabled", "none", "no", "0", "false"}:
            return {"thinking": {"type": "disabled"}}
        if mode in {"low", "medium", "high", "max"}:
            return {"reasoning_effort": mode}
        if mode.isdigit():
            level = int(mode)
            if 1 <= level <= 100:
                return {"reasoning_effort": level}
        return None

    def _ds4_server_url(self) -> str:
        """Return the DS4 server base URL with any trailing ``/v1`` stripped.

        Both ``/v1/messages`` and ``/v1/chat/completions`` are appended by
        callers, so this returns just the host root (e.g. ``http://127.0.0.1:8000``).
        """
        provider_def = PROVIDERS.get("ds4")
        base = provider_def.default_base_url if provider_def else "http://127.0.0.1:8000/v1"
        if provider_def and provider_def.base_url_env:
            base = os.environ.get(provider_def.base_url_env, base)
        base = base.rstrip("/")
        if base.endswith("/v1"):
            base = base[:-3]
        return base

    def _ds4_convert_tools_anthropic(
        self, tools: Optional[List[ToolDefinition]]
    ) -> Optional[List[Dict[str, Any]]]:
        """Convert ToolDefinition list to DS4 ``/v1/messages`` (Anthropic) format."""
        if not tools:
            return None
        return [
            {
                "name": t.name,
                "description": t.description or "",
                "input_schema": t.parameters or {"type": "object", "properties": {}},
            }
            for t in tools
        ]

    def _ds4_convert_to_anthropic(
        self, messages: List[Message]
    ) -> Tuple[Optional[str], List[Dict[str, Any]]]:
        """Convert gateway messages to DS4 ``/v1/messages`` format.

        Returns ``(system_text, messages)``:

        - System messages are joined and lifted to the top-level ``system`` field.
        - ``role="tool"`` messages become ``role="user"`` with ``tool_result``
          content blocks. Consecutive tool results are merged into a single
          user message, which the Anthropic spec requires when the previous
          assistant turn emitted multiple parallel ``tool_use`` blocks.
        - Assistant ``tool_calls`` become standalone ``tool_use`` blocks, each
          carrying the original ``id`` so DS4's exact-DSML replay map stays
          intact across turns.
        - Assistant reasoning becomes a ``thinking`` block. Laguna S 2.1
          explicitly requires prior reasoning to be preserved between tool
          calls; dropping it can make the model restart or stop reasoning.
        """
        system_parts: List[str] = []
        out: List[Dict[str, Any]] = []
        pending_tool_results: List[Dict[str, Any]] = []

        def flush_pending() -> None:
            if pending_tool_results:
                out.append({"role": "user", "content": list(pending_tool_results)})
                pending_tool_results.clear()

        for msg in messages:
            if msg.role == "system":
                if msg.content:
                    system_parts.append(
                        msg.content if isinstance(msg.content, str) else json.dumps(msg.content)
                    )
                continue

            if msg.role == "tool":
                content_text = (
                    msg.content
                    if isinstance(msg.content, str)
                    else (json.dumps(msg.content) if msg.content is not None else "")
                )
                pending_tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": msg.tool_call_id or "",
                        "content": content_text,
                    }
                )
                continue

            # Any non-tool message terminates the run of pending tool results.
            flush_pending()

            content_blocks: List[Dict[str, Any]] = []
            if msg.role == "assistant" and msg.reasoning_content:
                content_blocks.append(
                    {
                        "type": "thinking",
                        "thinking": msg.reasoning_content,
                    }
                )
            if msg.content:
                if isinstance(msg.content, str):
                    content_blocks.append({"type": "text", "text": msg.content})
                elif isinstance(msg.content, list):
                    for part in msg.content:
                        if isinstance(part, str):
                            content_blocks.append({"type": "text", "text": part})
                        elif isinstance(part, dict) and part.get("type") == "text":
                            content_blocks.append(
                                {"type": "text", "text": str(part.get("text") or "")}
                            )
                        elif isinstance(part, dict) and part.get("type") == "image_url":
                            image_url = part.get("image_url")
                            if isinstance(image_url, dict):
                                image_url = image_url.get("url")
                            if (
                                isinstance(image_url, str)
                                and image_url.startswith("data:")
                                and ";base64," in image_url
                            ):
                                header, encoded = image_url.split(";base64,", 1)
                                media_type = header[5:] or "image/png"
                                if media_type == "image/jpg":
                                    media_type = "image/jpeg"
                                if media_type in {"image/png", "image/jpeg"}:
                                    content_blocks.append(
                                        {
                                            "type": "image",
                                            "source": {
                                                "type": "base64",
                                                "media_type": media_type,
                                                "data": encoded,
                                            },
                                        }
                                    )
                        elif (
                            isinstance(part, dict)
                            and part.get("type") == "image"
                            and isinstance(part.get("source"), dict)
                        ):
                            content_blocks.append(dict(part))

            if msg.tool_calls:
                for tc in msg.tool_calls:
                    tc_id = tc.get("id")
                    if not tc_id:
                        # Without an id we cannot round-trip to a matching
                        # tool_result; drop the call rather than fabricate one
                        # that breaks DS4's exact-DSML replay map.
                        continue
                    func = tc.get("function", {}) or {}
                    args = func.get("arguments", "{}")
                    if isinstance(args, str):
                        try:
                            tc_input = json.loads(args) if args else {}
                        except json.JSONDecodeError:
                            tc_input = {}
                    elif isinstance(args, dict):
                        tc_input = args
                    else:
                        tc_input = {}
                    content_blocks.append(
                        {
                            "type": "tool_use",
                            "id": tc_id,
                            "name": func.get("name", ""),
                            "input": tc_input,
                        }
                    )

            if content_blocks:
                out.append({"role": msg.role, "content": content_blocks})

        flush_pending()

        system_text = "\n\n".join(system_parts).strip() or None
        return system_text, out

    async def _ds4_chat_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Handle DS4 directly through its OpenAI-compatible endpoint.

        DS4 is a local server; using LiteLLM's generic OpenAI adapter can add or
        transform parameters that strict local parsers reject. Keep the request
        payload small and explicit.
        """
        import aiohttp

        provider_def = PROVIDERS.get("ds4")
        base_url = provider_def.default_base_url if provider_def else "http://127.0.0.1:8000/v1"
        if provider_def and provider_def.base_url_env:
            base_url = os.environ.get(provider_def.base_url_env, base_url)

        url = f"{base_url.rstrip('/')}/chat/completions"

        request_data = {
            "model": model,
            "messages": self._convert_messages(messages),
        }
        if temperature is not None:
            request_data["temperature"] = temperature
        if max_tokens is not None:
            request_data["max_tokens"] = max_tokens
        if tools:
            request_data["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_data["tool_choice"] = tool_choice

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_local_dummy_api_key('ds4')}",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=request_data,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                ) as response:
                    response_text = await response.text()
                    if response.status >= 400:
                        raise GatewayError(
                            f"DS4 request failed with HTTP {response.status}.\n\n"
                            f"Endpoint: {url}\n"
                            f"Response: {response_text}",
                            provider="ds4",
                            model=model,
                        )
                    try:
                        response_data = json.loads(response_text)
                    except json.JSONDecodeError as e:
                        raise GatewayError(
                            f"DS4 returned non-JSON response from {url}:\n{response_text}",
                            provider="ds4",
                            model=model,
                        ) from e

            choice = response_data["choices"][0]
            message = choice["message"]
            usage_data = response_data.get("usage", {})
            usage = None
            if usage_data:
                usage = Usage(
                    prompt_tokens=usage_data.get("prompt_tokens", 0),
                    completion_tokens=usage_data.get("completion_tokens", 0),
                    total_tokens=usage_data.get("total_tokens", 0),
                    cached_tokens=_extract_cached_tokens(usage_data),
                )

            return GatewayResponse(
                content=message.get("content", "") or "",
                role=message.get("role", "assistant"),
                finish_reason=choice.get("finish_reason"),
                usage=usage,
                model=response_data.get("model", model),
                provider="ds4",
                tool_calls=message.get("tool_calls"),
                raw_response=response_data,
            )

        except aiohttp.ClientError as e:
            raise GatewayError(
                f"Cannot connect to DS4 server at {base_url}.\n\n"
                f"Start ds4-server, then retry:\n"
                f"./ds4-server --ctx 100000 --kv-disk-dir /tmp/ds4-kv --kv-disk-space-mb 8192\n\n"
                f"If DS4 is running somewhere else, set DS4_HOST.",
                provider="ds4",
                model=model,
            ) from e

    async def _ds4_messages_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        session_id: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Handle DS4 using /v1/messages (Anthropic-compatible API).

        This endpoint provides better tool calling support with the native
        Anthropic-style tool format and supports KV cache persistence via
        the server's rendered-prefix lookup for efficient context reuse.
        """
        import aiohttp

        url = f"{self._ds4_server_url()}/v1/messages"

        system_text, anthropic_messages = self._ds4_convert_to_anthropic(messages)

        request_data: Dict[str, Any] = {
            "model": model,
            "messages": anthropic_messages,
            "max_tokens": max_tokens or 8192,
        }
        if system_text:
            request_data["system"] = system_text
        if temperature is not None:
            request_data["temperature"] = temperature

        # Per-call reasoning override (kwarg wins over the env-based
        # SUPERQODE_DS4_THINKING default). DS4 expects the native
        # reasoning_effort field, not Anthropic budget_tokens.
        reasoning_effort = kwargs.pop("reasoning_effort", None)
        if reasoning_effort:
            resolved = self._resolve_reasoning_effort("ds4", model, reasoning_effort)
        else:
            resolved = self._ds4_thinking_config() or {}
        request_data.update(resolved)

        anthropic_tools = self._ds4_convert_tools_anthropic(tools)
        if anthropic_tools:
            request_data["tools"] = anthropic_tools
            request_data["tool_choice"] = {"type": "auto"}

        # DS4 doesn't accept structured_output_mode / task_budget on the
        # wire. Strip so leftover kwargs don't fan out into aiohttp by
        # accident in any future refactor.
        budget_for_credit: Optional[TaskTokenBudget] = kwargs.pop("task_budget", None)
        kwargs.pop("structured_output_mode", None)

        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "Authorization": f"Bearer {_local_dummy_api_key('ds4')}",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=request_data,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                ) as response:
                    response_text = await response.text()
                    if response.status >= 400:
                        raise GatewayError(
                            f"DS4 /v1/messages request failed with HTTP {response.status}.\n\n"
                            f"Endpoint: {url}\n"
                            f"Response: {response_text}",
                            provider="ds4",
                            model=model,
                        )

                    response_data = json.loads(response_text)

            content = response_data.get("content", [])
            text_content = ""
            thinking_parts: List[str] = []
            tool_calls = []

            for block in content:
                if block.get("type") == "text":
                    text_content += block.get("text", "")
                elif block.get("type") in {"thinking", "summary"}:
                    thinking = (
                        block.get("thinking") or block.get("summary") or block.get("text") or ""
                    )
                    if thinking:
                        thinking_parts.append(str(thinking))
                elif block.get("type") == "tool_use":
                    tool_calls.append(
                        {
                            "id": block.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": block.get("name", ""),
                                "arguments": json.dumps(block.get("input", {})),
                            },
                        }
                    )

            usage_data = response_data.get("usage", {})
            usage = None
            if usage_data:
                usage = Usage(
                    prompt_tokens=usage_data.get("input_tokens", 0),
                    completion_tokens=usage_data.get("output_tokens", 0),
                    total_tokens=usage_data.get("input_tokens", 0)
                    + usage_data.get("output_tokens", 0),
                )
                if budget_for_credit is not None:
                    budget_for_credit.credit(usage.total_tokens)

            return GatewayResponse(
                content=text_content,
                role="assistant",
                finish_reason=response_data.get("stop_reason"),
                usage=usage,
                model=response_data.get("model", model),
                provider="ds4",
                tool_calls=tool_calls if tool_calls else None,
                raw_response=response_data,
                thinking_content="".join(thinking_parts) or None,
            )

        except aiohttp.ClientError as e:
            raise GatewayError(
                f"Cannot connect to DS4 server at {self._ds4_server_url()}.\n\n"
                f"Start ds4-server, then retry:\n"
                f"./ds4-server --ctx 32768 --kv-disk-dir /tmp/ds4-kv --kv-disk-space-mb 8192\n\n"
                f"For long coding sessions, use --ctx 100000 if you have memory headroom. "
                f"Think Max requires --ctx >= 393216.\n\n"
                f"If DS4 is running somewhere else, set DS4_HOST.",
                provider="ds4",
                model=model,
            ) from e

    async def _ds4_messages_stream(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        **kwargs,
    ) -> AsyncIterator[StreamChunk]:
        """Handle DS4 streaming with /v1/messages (Anthropic-compatible API).

        Uses SSE streaming for real-time token-by-token output with proper
        tool call handling.
        """
        import aiohttp

        url = f"{self._ds4_server_url()}/v1/messages"

        system_text, anthropic_messages = self._ds4_convert_to_anthropic(messages)

        request_data: Dict[str, Any] = {
            "model": model,
            "messages": anthropic_messages,
            "max_tokens": max_tokens or 8192,
            "stream": True,
        }
        if system_text:
            request_data["system"] = system_text
        if temperature is not None:
            request_data["temperature"] = temperature

        reasoning_effort = kwargs.pop("reasoning_effort", None)
        if reasoning_effort:
            resolved = self._resolve_reasoning_effort("ds4", model, reasoning_effort)
        else:
            resolved = self._ds4_thinking_config() or {}
        request_data.update(resolved)

        anthropic_tools = self._ds4_convert_tools_anthropic(tools)
        if anthropic_tools:
            request_data["tools"] = anthropic_tools
            request_data["tool_choice"] = {"type": "auto"}

        headers = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
            "Authorization": f"Bearer {_local_dummy_api_key('ds4')}",
        }

        try:
            async with aiohttp.ClientSession() as session:
                async with session.post(
                    url,
                    json=request_data,
                    headers=headers,
                    timeout=aiohttp.ClientTimeout(total=self.timeout),
                ) as response:
                    if response.status >= 400:
                        response_text = await response.text()
                        raise GatewayError(
                            f"DS4 streaming request failed with HTTP {response.status}.\n\n"
                            f"Response: {response_text}",
                            provider="ds4",
                            model=model,
                        )

                    # Parse the Anthropic SSE event stream. Per the spec, tool
                    # argument fragments arrive as ``input_json_delta`` events
                    # whose ``partial_json`` field is a raw substring of the
                    # final JSON  -  not a parseable object. We must concatenate
                    # the fragments and parse once at ``content_block_stop``.
                    # ``stop_reason`` and ``usage`` arrive on ``message_delta``,
                    # not on ``message_stop``.
                    final_stop_reason: Optional[str] = None
                    final_usage_data: Dict[str, Any] = {}
                    tool_blocks: Dict[int, Dict[str, Any]] = {}
                    tool_arg_buffers: Dict[int, str] = {}

                    async for line in response.content:
                        line = line.decode("utf-8").strip()
                        if not line.startswith("data:"):
                            continue

                        data = line[5:].strip()
                        if not data or data == "[DONE]":
                            continue

                        try:
                            event = json.loads(data)
                        except json.JSONDecodeError:
                            continue

                        event_type = event.get("type", "")

                        if event_type == "message_start":
                            msg_payload = event.get("message", {}) or {}
                            usage = msg_payload.get("usage")
                            if isinstance(usage, dict):
                                final_usage_data.update(usage)

                        elif event_type == "content_block_start":
                            index = event.get("index", 0)
                            block = event.get("content_block") or event.get("block") or {}
                            if block.get("type") == "tool_use":
                                tool_blocks[index] = {
                                    "id": block.get("id", ""),
                                    "type": "function",
                                    "function": {
                                        "name": block.get("name", ""),
                                        "arguments": "",
                                    },
                                }
                                tool_arg_buffers[index] = ""

                        elif event_type == "content_block_delta":
                            delta = event.get("delta", {})
                            delta_type = delta.get("type")
                            index = event.get("index", 0)

                            if delta_type == "text_delta":
                                text = delta.get("text", "")
                                if text:
                                    yield StreamChunk(
                                        content=text,
                                        role="assistant",
                                        finish_reason=None,
                                    )
                            elif delta_type == "input_json_delta":
                                if index in tool_arg_buffers:
                                    tool_arg_buffers[index] += delta.get("partial_json", "")
                            elif delta_type in ("thinking_delta", "summary_delta"):
                                thinking = (
                                    delta.get("thinking")
                                    or delta.get("text")
                                    or delta.get("summary")
                                    or ""
                                )
                                if thinking:
                                    yield StreamChunk(
                                        content="",
                                        role="assistant",
                                        finish_reason=None,
                                        thinking_content=thinking,
                                    )

                        elif event_type == "content_block_stop":
                            index = event.get("index", 0)
                            if index in tool_blocks:
                                raw = tool_arg_buffers.get(index, "") or "{}"
                                try:
                                    json.loads(raw)
                                    tool_blocks[index]["function"]["arguments"] = raw
                                except json.JSONDecodeError:
                                    tool_blocks[index]["function"]["arguments"] = "{}"

                        elif event_type == "message_delta":
                            delta = event.get("delta", {})
                            stop_reason = delta.get("stop_reason")
                            if stop_reason:
                                final_stop_reason = stop_reason
                            usage = event.get("usage")
                            if isinstance(usage, dict):
                                final_usage_data.update(usage)

                        elif event_type == "message_stop":
                            tool_calls_out = [
                                tc
                                for _, tc in sorted(tool_blocks.items())
                                if tc.get("function", {}).get("name")
                            ] or None

                            usage_obj: Optional[Usage] = None
                            if final_usage_data:
                                prompt_tokens = int(final_usage_data.get("input_tokens") or 0)
                                completion_tokens = int(final_usage_data.get("output_tokens") or 0)
                                usage_obj = Usage(
                                    prompt_tokens=prompt_tokens,
                                    completion_tokens=completion_tokens,
                                    total_tokens=prompt_tokens + completion_tokens,
                                )

                            yield StreamChunk(
                                content="",
                                role="assistant",
                                finish_reason=final_stop_reason or "end_turn",
                                tool_calls=tool_calls_out,
                                usage=usage_obj,
                            )

        except aiohttp.ClientError as e:
            raise GatewayError(
                f"Cannot connect to DS4 server at {self._ds4_server_url()}",
                provider="ds4",
                model=model,
            ) from e

    async def _mlx_stream_completion(
        self,
        messages: List[Message],
        model: str,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> AsyncIterator[StreamChunk]:
        """Handle MLX streaming completion directly."""
        from ..local.mlx import MLXClient

        client = MLXClient(host=kwargs.get("api_base") or kwargs.get("base_url"))

        # Convert messages to OpenAI format
        openai_messages = []
        for msg in messages:
            openai_msg = {"role": msg.role, "content": msg.content}
            if msg.name:
                openai_msg["name"] = msg.name
            if msg.tool_calls:
                openai_msg["tool_calls"] = msg.tool_calls
            if msg.tool_call_id:
                openai_msg["tool_call_id"] = msg.tool_call_id
            openai_messages.append(openai_msg)

        request_data = {
            "model": model,
            "messages": openai_messages,
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if temperature is not None:
            request_data["temperature"] = temperature
        if max_tokens is not None:
            request_data["max_tokens"] = max_tokens
        if tools:
            request_data["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_data["tool_choice"] = tool_choice
        self._apply_local_request_shaping("mlx", model, request_data, bool(tools))
        from ..local.mlx_stream import MLXStream

        from contextlib import aclosing

        stream = MLXStream(self, model)
        try:
            async with aclosing(
                client._async_stream_request(
                    "/v1/chat/completions", request_data, timeout=self.timeout
                )
            ) as packets:
                async for packet in packets:
                    for chunk in stream.feed(packet):
                        yield chunk
            yield stream.final()

        except GatewayError:
            raise
        except Exception as e:
            # Provide more specific MLX error messages
            error_msg = str(e)
            if "broadcast_shapes" in error_msg or "cannot be broadcast" in error_msg:
                raise GatewayError(
                    f"MLX server encountered a KV cache conflict (concurrent request issue).\n\n"
                    f"This happens when multiple requests are sent to the MLX server simultaneously.\n"
                    f"MLX servers can only handle one request at a time to avoid memory conflicts.\n\n"
                    f"To fix:\n"
                    f"1. [yellow]Wait for any running requests to complete[/yellow]\n"
                    f"2. [cyan]superqode providers mlx list[/cyan] - Check server status\n"
                    f"3. If server crashed: [cyan]superqode providers mlx server --model {model}[/cyan] - Restart server\n"
                    f"4. Try your request again with only one active session\n\n"
                    f"[dim]💡 MLX Tip: Each model needs its own server instance for concurrent use[/dim]",
                    provider="mlx",
                    model=model,
                ) from e
            elif "Connection refused" in error_msg:
                raise GatewayError(
                    f"Cannot connect to MLX server at http://localhost:8080.\n\n"
                    f"MLX server is not running. To fix:\n\n"
                    f"1. [cyan]superqode providers mlx setup[/cyan] - Complete setup guide\n"
                    f"2. [cyan]superqode providers mlx server --model {model}[/cyan] - Get server command\n"
                    f"3. Run the server command in a separate terminal\n"
                    f"4. Try connecting again",
                    provider="mlx",
                    model=model,
                ) from e
            elif (
                isinstance(e, TimeoutError)
                or "Connection timed out" in error_msg
                or "timeout" in error_msg.lower()
            ):
                raise GatewayError(
                    f"MLX server timed out. Large MLX models (like {model}) can take 1-2 minutes for first response.\n\n"
                    f"Please wait and try again. If this persists:\n"
                    f"1. Check server is still running: [cyan]superqode providers mlx list[/cyan]\n"
                    f"2. Try a smaller model for testing\n"
                    f"3. Restart the server if needed",
                    provider="mlx",
                    model=model,
                ) from e
            else:
                raise GatewayError(
                    f"MLX request failed: {error_msg}", provider="mlx", model=model
                ) from e

    async def chat_completion(
        self,
        messages,
        model,
        provider=None,
        temperature=None,
        max_tokens=None,
        tools=None,
        tool_choice=None,
        **kwargs,
    ):
        from superqode.evaluation.usage_scope import current_usage_scope

        scope = current_usage_scope()

        async def call():
            return await self._local_chat_completion(
                messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
            )

        return (
            await scope.request(
                call,
                provider or split_provider_model_ref(model).provider,
                model,
                kwargs.get("api_base") or kwargs.get("base_url"),
            )
            if scope
            else await call()
        )

    async def _local_chat_completion(
        self,
        messages,
        model,
        provider=None,
        temperature=None,
        max_tokens=None,
        tools=None,
        tool_choice=None,
        **kwargs,
    ):
        from superqode.local.execution import LocalTurn, is_local

        route = provider or split_provider_model_ref(model).provider
        if not is_local(route):
            return await self._chat_completion(
                messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
            )
        async with LocalTurn(route, model) as turn:
            result = await turn.run(
                self._chat_completion(
                    messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
                )
            )
            turn.observe(
                text=bool(result.content),
                thinking=bool(result.thinking_content),
                tools=bool(result.tool_calls),
                terminal=bool(result.finish_reason),
                usage=result.usage,
            )
            return result

    async def stream_completion(
        self,
        messages,
        model,
        provider=None,
        temperature=None,
        max_tokens=None,
        tools=None,
        tool_choice=None,
        **kwargs,
    ):
        from superqode.evaluation.usage_scope import current_usage_scope

        if current_usage_scope() is not None:
            response = await self.chat_completion(
                messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
            )
            yield StreamChunk(
                content=response.content,
                thinking_content=response.thinking_content,
                tool_calls=response.tool_calls,
                usage=response.usage,
                cost=response.cost,
                finish_reason=response.finish_reason,
            )
            return
        from contextlib import aclosing
        from superqode.local.execution import LocalTurn, is_local

        route = provider or split_provider_model_ref(model).provider
        async with aclosing(
            self._stream_completion(
                messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
            )
        ) as chunks:
            if not is_local(route):
                async for chunk in chunks:
                    yield chunk
                return
            async with LocalTurn(route, model) as turn:
                while True:
                    try:
                        chunk = await turn.next(chunks)
                    except StopAsyncIteration:
                        break
                    turn.observe(
                        text=bool(chunk.content),
                        thinking=bool(chunk.thinking_content),
                        tools=bool(chunk.tool_calls),
                        terminal=bool(chunk.finish_reason),
                        usage=chunk.usage,
                    )
                    yield chunk

    async def _native_local_stream(
        self, messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
    ):
        from contextlib import aclosing

        budget = kwargs.get("task_budget")
        credited = 0

        if tool_choice == "none":
            tools = None
        elif tool_choice not in (None, "auto"):
            raise InvalidRequestError(
                "This local runtime accepts automatic tools or no tools; forced tool selection is unavailable",
                provider=provider,
            )
        try:
            if provider == "apple-foundation":
                if kwargs.get("reasoning_effort") not in (None, "off", "none"):
                    raise InvalidRequestError(
                        "Apple's on-device model has no configurable reasoning effort; use a short, explicit task",
                        provider=provider,
                    )
                from superqode.local.apple import stream as source

                from uuid import uuid4

                session_id = self.__dict__.setdefault("_apple_session_id", uuid4().hex)
                chunks = source(
                    messages,
                    model,
                    tools=tools,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=kwargs.get("response_format"),
                    session_id=session_id,
                    requested_context=kwargs.get("apple_context_limit"),
                )
            elif provider == "swift-mlx":
                from superqode.local.swift_mlx import stream as source

                if kwargs.get("reasoning_effort") not in (None, "off", "none"):
                    raise InvalidRequestError(
                        "Swift MLX runs the supported models with thinking disabled",
                        provider=provider,
                    )
                chunks = source(
                    messages,
                    model,
                    tools=tools,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=kwargs.get("response_format"),
                    requested_context=kwargs.get("swift_mlx_context_limit"),
                )
            else:
                from superqode.local.runtimes import selected_runtime, stream as source

                spec = selected_runtime()
                from superqode.local.runtimes import loopback_url

                override = kwargs.get("api_base") or kwargs.get("base_url")
                if override and loopback_url(override) != spec.endpoint:
                    raise InvalidRequestError(
                        "Reconnect the saved runtime to change its endpoint; per-request endpoint overrides are refused",
                        provider=provider,
                    )
                chunks = source(
                    spec,
                    messages,
                    model,
                    key=kwargs.get("api_key") or os.environ.get("LOCAL_RUNTIME_API_KEY"),
                    tools=tools,
                    max_tokens=max_tokens,
                    temperature=temperature,
                    response_format=kwargs.get("response_format"),
                    reasoning_effort=kwargs.get("reasoning_effort"),
                    timeout=kwargs.get("timeout") or kwargs.get("timeout_seconds") or 180,
                )
            async with aclosing(chunks):
                async for chunk in chunks:
                    if budget is not None and chunk.usage is not None:
                        # Usage can be repeated on a terminal chunk. Credit
                        # cumulative totals once for both completion modes.
                        total = chunk.usage.total_tokens
                        budget.credit(max(0, total - credited))
                        credited = max(credited, total)
                    yield chunk
        except GatewayError:
            raise
        except Exception as exc:
            # Do not include vendor bodies/headers that could echo a credential.
            if isinstance(exc, ValueError):
                message = str(exc)
                for secret in (kwargs.get("api_key"), os.environ.get("LOCAL_RUNTIME_API_KEY")):
                    if isinstance(secret, str) and secret:
                        message = message.replace(secret, "[redacted]")
                message = message[:1000]
            else:
                message = "Local model request failed. Check the server, model, API key and loaded context in Local AI."
            raise GatewayError(message, provider=provider, model=model) from None

    async def _chat_completion(
        self,
        messages: List[Message],
        model: str,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> GatewayResponse:
        """Make a chat completion request via LiteLLM."""

        # Determine provider from model string if not specified.
        if provider:
            provider = normalize_provider_id(provider)
            model = normalize_model_for_provider(provider, model)
        else:
            parsed = split_provider_model_ref(model)
            provider = parsed.provider or "unknown"
            model = parsed.model

        messages, max_tokens = await self._guard_local_request(
            messages, model, provider, max_tokens, tools, kwargs
        )

        # Per-task budget pre-check. Done before any provider dispatch so
        # DS4 / MLX / LMStudio all share the fail-fast behavior; the
        # specialized methods credit usage themselves on the way out.
        # We peek without popping so dispatched methods can still credit.
        task_budget: Optional[TaskTokenBudget] = kwargs.get("task_budget")
        if task_budget is not None:
            task_budget.check()

        if provider in {"local-openai", "apple-foundation", "swift-mlx"}:
            content, thinking, calls, usage, finish = [], [], None, None, None
            async for chunk in self._native_local_stream(
                messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
            ):
                content.append(chunk.content)
                thinking.append(chunk.thinking_content or "")
                calls, usage, finish = (
                    chunk.tool_calls or calls,
                    chunk.usage or usage,
                    chunk.finish_reason or finish,
                )
            return GatewayResponse(
                content="".join(content),
                thinking_content="".join(thinking) or None,
                tool_calls=calls,
                usage=usage,
                finish_reason=finish,
                model=model,
                provider=provider,
            )

        # Special handling for MLX - use direct client instead of LiteLLM
        if provider == "mlx":
            return await self._mlx_chat_completion(
                messages, model, temperature, max_tokens, tools, tool_choice, **kwargs
            )

        # Special handling for LM Studio - use direct client to avoid cloud API
        if provider == "lmstudio":
            return await self._lmstudio_chat_completion(
                messages, model, temperature, max_tokens, tools, tool_choice, **kwargs
            )

        # Special handling for DS4 - use Anthropic-compatible /v1/messages endpoint
        # for better tool calling and KV cache support
        if provider == "ds4":
            return await self._ds4_messages_completion(
                messages, model, temperature, max_tokens, tools, **kwargs
            )

        if provider == "grok-cli" and not provider_api_key(PROVIDERS["grok-cli"]):
            raise AuthenticationError(
                "The imported Grok CLI session is missing or expired. "
                "Run `grok login`, then `:grok api` to refresh it.",
                provider=provider,
                model=model,
                error_type="authentication",
            )

        # Set up provider environment (skip eager LiteLLM import so the direct
        # OpenAI-compatible HTTPX fast path pays ~45ms instead of ~810-1300ms).
        self._setup_provider_env(provider)
        await self._load_doubleword_tariffs(provider)

        # Build request
        request_kwargs = {
            "messages": self._apply_prompt_caching(
                self._convert_messages(messages), provider, model
            ),
            "timeout": self.timeout,
        }

        # Explicitly pass API keys for providers that need them
        # Some LiteLLM versions require explicit api_key parameter.
        provider_def = _resolve_provider_def(provider)
        if provider_def:
            api_key = _request_api_key(provider, provider_def)
            if api_key and "api_key" not in request_kwargs:
                request_kwargs["api_key"] = api_key

        # models.dev-synthesized providers: inject api_base/api_key explicitly.
        self._apply_dynamic_provider(provider, request_kwargs, model=model)

        if temperature is not None:
            request_kwargs["temperature"] = temperature
        if max_tokens is not None:
            request_kwargs["max_tokens"] = max_tokens
        if tools:
            request_kwargs["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_kwargs["tool_choice"] = tool_choice

        # Provider-neutral reasoning effort + structured output. Pulled
        # from kwargs so callers can pass them through transparently;
        # the gateway translates to whatever the backend expects.
        reasoning_effort = kwargs.pop("reasoning_effort", None)
        structured_output_mode = kwargs.pop("structured_output_mode", None)
        response_schema = kwargs.get("response_schema")
        if reasoning_effort and provider not in STUDIO_PROVIDERS:
            request_kwargs.update(self._resolve_reasoning_effort(provider, model, reasoning_effort))
        if structured_output_mode:
            request_kwargs.update(
                self._resolve_structured_output_mode(
                    provider, structured_output_mode, response_schema is not None
                )
            )
            # Internal-only marker  -  strip before sending to LiteLLM.
            request_kwargs.pop("_structured_output_mode", None)

        # Strip the budget marker  -  it's our concern, not LiteLLM's.
        # (Pre-check already happened at the dispatcher's entry point.)
        budget_for_credit: Optional[TaskTokenBudget] = kwargs.pop("task_budget", None)

        # Add any remaining extra kwargs
        request_kwargs.update(kwargs)
        self._apply_model_studio_options(provider, model, reasoning_effort, request_kwargs)

        # Local-model tuning (Ollama num_ctx, keep_alive, tool-temp clamp).
        # Applied after kwargs merge so user overrides via extra kwargs win.
        self._apply_local_request_shaping(provider, model, request_kwargs, bool(tools))
        self._apply_zai_request_shaping(provider, model, request_kwargs)
        self._apply_kimi_k3_request_shaping(provider, model, request_kwargs)
        apply_gemini_next_request_shaping(provider, model, request_kwargs, reasoning_effort)
        self._apply_openai_responses_shaping(provider, model, request_kwargs)
        self._apply_doubleword_request(provider, model, request_kwargs, reasoning_effort)
        self._apply_amazon_request(provider, model, request_kwargs, reasoning_effort)

        try:
            model_candidates = self._get_model_candidates(provider, model)
            if self._can_use_fast_anthropic_http(provider):
                from superqode.evaluation.usage_scope import current_usage_scope
                from .anthropic_fast import fast_anthropic_completion

                fast_retries = (
                    0 if current_usage_scope() is not None else self._rate_limit_retries()
                )
                last_fast_error = None
                for i, candidate in enumerate(model_candidates):
                    try:
                        return await fast_anthropic_completion(
                            model=model,
                            candidate_model=candidate,
                            request_kwargs=request_kwargs,
                            track_costs=self.track_costs,
                            budget_for_credit=budget_for_credit,
                            retries=fast_retries,
                        )
                    except Exception as e:
                        if current_usage_scope() is not None:
                            raise
                        last_fast_error = e
                        is_last = i == len(model_candidates) - 1
                        retryable = self._is_model_not_found_error(
                            e
                        ) or self._is_retryable_provider_transport_error(e)
                        if is_last or not retryable:
                            raise
                if last_fast_error is not None:
                    raise last_fast_error

            if self._can_use_fast_openai_http(provider, model, request_kwargs):
                from superqode.evaluation.usage_scope import current_usage_scope
                from .openai_fast import fast_chat_completion

                fast_retries = (
                    0 if current_usage_scope() is not None else self._rate_limit_retries()
                )
                last_fast_error = None
                for i, candidate in enumerate(model_candidates):
                    try:
                        return await fast_chat_completion(
                            provider=provider,
                            model=model,
                            candidate_model=candidate,
                            request_kwargs=request_kwargs,
                            track_costs=self.track_costs,
                            budget_for_credit=budget_for_credit,
                            retries=fast_retries,
                        )
                    except Exception as e:
                        if current_usage_scope() is not None:
                            raise
                        last_fast_error = e
                        is_last = i == len(model_candidates) - 1
                        retryable = self._is_model_not_found_error(
                            e
                        ) or self._is_retryable_provider_transport_error(e)
                        if is_last or not retryable:
                            raise
                if last_fast_error is not None:
                    raise last_fast_error

            response = None
            last_error = None
            for i, candidate in enumerate(model_candidates):
                request_kwargs["model"] = candidate
                try:
                    response = await self._acompletion_with_retry(request_kwargs)
                    break
                except Exception as e:
                    from superqode.evaluation.usage_scope import current_usage_scope

                    if current_usage_scope() is not None:
                        raise
                    last_error = e
                    is_last = i == len(model_candidates) - 1
                    retryable = self._is_model_not_found_error(
                        e
                    ) or self._is_retryable_provider_transport_error(e)
                    if is_last or not retryable:
                        raise
                    continue

            if response is None and last_error is not None:
                raise last_error

            # Extract response data
            choice = response.choices[0]
            message = choice.message

            # Parse content - handle Ollama JSON responses and detect empty responses
            content = message.content or ""

            # Check if response is completely empty (no content, no tool calls)
            if not content.strip() and not (hasattr(message, "tool_calls") and message.tool_calls):
                # This model returned nothing - provide a helpful error
                content = f"⚠️ Model '{provider}/{model}' returned an empty response.\n\nThis usually means:\n• The model is not properly configured or available\n• The model may be overloaded or rate-limited\n• Check that the model exists and is accessible\n\nTry using a different model or check your provider configuration."

            elif isinstance(content, str) and content.strip().startswith("{"):
                try:
                    parsed = json.loads(content)
                    # Extract text from common Ollama JSON formats
                    if isinstance(parsed, dict):
                        # Try common fields in order of preference
                        content = (
                            parsed.get("response")
                            or parsed.get("message")
                            or parsed.get("content")
                            or parsed.get("text")
                            or parsed.get("answer")
                            or parsed.get("output")
                            or content
                        )
                        # If content is still a dict, try to extract from it
                        if isinstance(content, dict):
                            content = (
                                content.get("content")
                                or content.get("text")
                                or content.get("message")
                                or str(content)
                            )
                        elif not isinstance(content, str):
                            content = str(content)
                except (json.JSONDecodeError, AttributeError):
                    # Not valid JSON or can't parse, use as-is
                    pass

            # Build usage info
            usage = None
            if response.usage:
                usage = Usage(
                    prompt_tokens=response.usage.prompt_tokens or 0,
                    completion_tokens=response.usage.completion_tokens or 0,
                    total_tokens=response.usage.total_tokens or 0,
                    cached_tokens=_extract_cached_tokens(response.usage),
                )
                if budget_for_credit is not None:
                    budget_for_credit.credit(usage.total_tokens)

            # Build cost info if tracking enabled
            cost = None
            if self.track_costs and hasattr(response, "_hidden_params"):
                hidden = response._hidden_params or {}
                if "response_cost" in hidden:
                    cost = Cost(total_cost=hidden["response_cost"])
            if self.track_costs and provider == "doubleword" and usage is not None:
                from superqode.providers.doubleword import price_usage

                priced = price_usage(model, response.usage)
                if priced is not None:
                    cost = priced
            elif (
                self.track_costs
                and provider == "amazon"
                and usage is not None
                and (cost is None or cost.total_cost is None)
            ):
                from superqode.providers.amazon import price_usage as price_amazon_usage

                priced = price_amazon_usage(model, response.usage)
                if priced is not None:
                    cost = priced

            # Extract thinking/reasoning content from response
            thinking_content = None
            thinking_tokens = None

            # Check for extended thinking in various formats
            if hasattr(response, "_hidden_params"):
                hidden = response._hidden_params or {}
                # Claude extended thinking
                if "thinking" in hidden:
                    thinking_content = hidden["thinking"]
                elif "reasoning" in hidden:
                    thinking_content = hidden["reasoning"]
                # o1 reasoning tokens
                elif "reasoning_tokens" in hidden:
                    thinking_content = hidden.get("reasoning_content", "")
                    thinking_tokens = hidden.get("reasoning_tokens", 0)

            # Check raw response for thinking fields
            if not thinking_content and hasattr(response, "response_msgs"):
                # Some providers expose thinking in response_msgs
                for msg in response.response_msgs:
                    if hasattr(msg, "thinking") and msg.thinking:
                        thinking_content = msg.thinking
                        break

            # Check message for thinking fields (Claude format)
            if not thinking_content and hasattr(message, "thinking"):
                thinking_content = message.thinking
            if not thinking_content and hasattr(message, "reasoning_content"):
                thinking_content = message.reasoning_content

            # Check for stop_reason indicating thinking (Claude extended thinking)
            if not thinking_content and choice.finish_reason == "thinking":
                # Extended thinking mode - content might be in a different field
                if hasattr(choice, "thinking") and choice.thinking:
                    thinking_content = choice.thinking
                elif hasattr(message, "thinking") and message.thinking:
                    thinking_content = message.thinking

            # Extract thinking tokens from usage if available
            if thinking_content and usage and not thinking_tokens:
                # Some providers report thinking tokens separately
                if hasattr(response, "_hidden_params"):
                    hidden = response._hidden_params or {}
                    thinking_tokens = hidden.get("thinking_tokens") or hidden.get(
                        "reasoning_tokens"
                    )

            # Normalize tool calls from LiteLLM response (may be objects or dicts)
            tool_calls = None
            if hasattr(message, "tool_calls") and message.tool_calls:
                tool_calls = self._normalize_tool_calls(message.tool_calls)

            # Local models often emit tool calls in-band as text instead of
            # via the OpenAI tool_calls channel. If no native tool calls
            # came back and we're talking to a local provider, scan content
            # for <tool_call> / fenced JSON / bare function-call patterns.
            if (
                not tool_calls
                and provider in self._LOCAL_SHAPED_PROVIDERS
                and isinstance(content, str)
            ):
                stripped, extracted = self._extract_inline_tool_calls(content)
                if extracted:
                    tool_calls = extracted
                    content = stripped

            return GatewayResponse(
                content=content,
                role=message.role,
                finish_reason=choice.finish_reason,
                usage=usage,
                cost=cost,
                model=response.model,
                provider=provider,
                tool_calls=tool_calls,
                raw_response=response,
                thinking_content=thinking_content,
                thinking_tokens=thinking_tokens,
            )

        except GatewayError:
            raise
        except Exception as e:
            self._handle_litellm_error(e, provider, model)

    async def _stream_completion(
        self,
        messages: List[Message],
        model: str,
        provider: Optional[str] = None,
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None,
        tools: Optional[List[ToolDefinition]] = None,
        tool_choice: Optional[str] = None,
        **kwargs,
    ) -> AsyncIterator[StreamChunk]:
        """Make a streaming chat completion request via LiteLLM."""

        # Determine provider from model string if not specified.
        if provider:
            provider = normalize_provider_id(provider)
            model = normalize_model_for_provider(provider, model)
        else:
            parsed = split_provider_model_ref(model)
            provider = parsed.provider or "unknown"
            model = parsed.model

        messages, max_tokens = await self._guard_local_request(
            messages, model, provider, max_tokens, tools, kwargs
        )

        # Per-task budget pre-check (mirrors chat_completion).
        task_budget: Optional[TaskTokenBudget] = kwargs.get("task_budget")
        if task_budget is not None:
            task_budget.check()

        if provider in {"local-openai", "apple-foundation", "swift-mlx"}:
            from contextlib import aclosing

            async with aclosing(
                self._native_local_stream(
                    messages, model, provider, temperature, max_tokens, tools, tool_choice, **kwargs
                )
            ) as stream:
                async for chunk in stream:
                    yield chunk
            return

        # Special handling for MLX - use direct client instead of LiteLLM
        if provider == "mlx":
            from contextlib import aclosing

            async with aclosing(
                self._mlx_stream_completion(
                    messages, model, temperature, max_tokens, tools, tool_choice, **kwargs
                )
            ) as stream:
                async for chunk in stream:
                    yield chunk
            return

        # DS4 - use /v1/messages streaming for better tool calling and KV cache support
        if provider == "ds4":
            async for chunk in self._ds4_messages_stream(
                messages, model, temperature, max_tokens, tools, **kwargs
            ):
                yield chunk
            return

        if provider == "grok-cli" and not provider_api_key(PROVIDERS["grok-cli"]):
            raise AuthenticationError(
                "The imported Grok CLI session is missing or expired. "
                "Run `grok login`, then `:grok api` to refresh it.",
                provider=provider,
                model=model,
                error_type="authentication",
            )

        # Set up provider environment (skip eager LiteLLM import so the direct
        # OpenAI-compatible HTTPX fast path pays ~45ms instead of ~810-1300ms).
        self._setup_provider_env(provider)
        await self._load_doubleword_tariffs(provider)

        # Build request
        request_kwargs = {
            "messages": self._apply_prompt_caching(
                self._convert_messages(messages), provider, model
            ),
            "stream": True,
            "timeout": self.timeout,
        }

        # Ollama's OpenAI-compatible chat stream can include exact prompt and
        # completion counts on its terminal usage chunk. Ask LiteLLM to retain
        # that chunk so the TUI can show real per-turn tokens.
        if provider == "ollama":
            request_kwargs["stream_options"] = {"include_usage": True}

        if temperature is not None:
            request_kwargs["temperature"] = temperature
        if max_tokens is not None:
            request_kwargs["max_tokens"] = max_tokens
        if tools:
            request_kwargs["tools"] = self._convert_tools(tools)
        if tool_choice:
            request_kwargs["tool_choice"] = tool_choice

        # Explicitly pass API keys for providers that need them
        # Some LiteLLM versions require explicit api_key parameter.
        provider_def = _resolve_provider_def(provider)
        if provider_def:
            api_key = _request_api_key(provider, provider_def)
            if api_key and "api_key" not in request_kwargs:
                request_kwargs["api_key"] = api_key

        # models.dev-synthesized providers: inject api_base/api_key explicitly.
        self._apply_dynamic_provider(provider, request_kwargs, model=model)

        # Provider-neutral reasoning + structured output (stream path).
        reasoning_effort = kwargs.pop("reasoning_effort", None)
        structured_output_mode = kwargs.pop("structured_output_mode", None)
        response_schema = kwargs.get("response_schema")
        if reasoning_effort and provider not in STUDIO_PROVIDERS:
            request_kwargs.update(self._resolve_reasoning_effort(provider, model, reasoning_effort))
        if structured_output_mode:
            request_kwargs.update(
                self._resolve_structured_output_mode(
                    provider, structured_output_mode, response_schema is not None
                )
            )
            request_kwargs.pop("_structured_output_mode", None)

        self._apply_zai_stream_shaping(
            provider,
            request_kwargs,
            has_tools=bool(tools),
        )

        # Strip budget marker; pre-check already happened above.
        budget_for_credit: Optional[TaskTokenBudget] = kwargs.pop("task_budget", None)

        request_kwargs.update(kwargs)
        self._apply_model_studio_options(provider, model, reasoning_effort, request_kwargs)

        # Local-model tuning. Same rationale as in chat_completion.
        self._apply_local_request_shaping(provider, model, request_kwargs, bool(tools))
        self._apply_zai_request_shaping(provider, model, request_kwargs)
        self._apply_kimi_k3_request_shaping(provider, model, request_kwargs)
        apply_gemini_next_request_shaping(provider, model, request_kwargs, reasoning_effort)
        self._apply_openai_responses_shaping(provider, model, request_kwargs)
        self._apply_doubleword_request(provider, model, request_kwargs, reasoning_effort)
        self._apply_amazon_request(provider, model, request_kwargs, reasoning_effort)

        try:
            model_candidates = self._get_model_candidates(provider, model)
            if self._can_use_fast_anthropic_http(provider):
                from superqode.evaluation.usage_scope import current_usage_scope
                from .anthropic_fast import fast_anthropic_stream

                fast_retries = (
                    0 if current_usage_scope() is not None else self._rate_limit_retries()
                )
                last_fast_error = None
                for i, candidate in enumerate(model_candidates):
                    yielded_any = False
                    try:
                        async for chunk in fast_anthropic_stream(
                            model=model,
                            candidate_model=candidate,
                            request_kwargs=request_kwargs,
                            track_costs=self.track_costs,
                            budget_for_credit=budget_for_credit,
                            retries=fast_retries,
                        ):
                            yielded_any = True
                            yield chunk
                        return
                    except Exception as e:
                        if yielded_any or current_usage_scope() is not None:
                            raise
                        last_fast_error = e
                        is_last = i == len(model_candidates) - 1
                        retryable = self._is_model_not_found_error(
                            e
                        ) or self._is_retryable_provider_transport_error(e)
                        if is_last or not retryable:
                            raise
                if last_fast_error is not None:
                    raise last_fast_error

            if self._can_use_fast_openai_http(provider, model, request_kwargs):
                from superqode.evaluation.usage_scope import current_usage_scope
                from .openai_fast import fast_stream_completion

                fast_retries = (
                    0 if current_usage_scope() is not None else self._rate_limit_retries()
                )
                last_fast_error = None
                for i, candidate in enumerate(model_candidates):
                    yielded_any = False
                    try:
                        async for chunk in fast_stream_completion(
                            provider=provider,
                            model=model,
                            candidate_model=candidate,
                            request_kwargs=request_kwargs,
                            track_costs=self.track_costs,
                            budget_for_credit=budget_for_credit,
                            retries=fast_retries,
                        ):
                            yielded_any = True
                            yield chunk
                        return
                    except Exception as e:
                        if yielded_any or current_usage_scope() is not None:
                            raise
                        last_fast_error = e
                        is_last = i == len(model_candidates) - 1
                        retryable = self._is_model_not_found_error(
                            e
                        ) or self._is_retryable_provider_transport_error(e)
                        if is_last or not retryable:
                            raise
                if last_fast_error is not None:
                    raise last_fast_error

            response = None
            last_error = None
            for i, candidate in enumerate(model_candidates):
                request_kwargs["model"] = candidate
                try:
                    response = await self._acompletion_with_retry(request_kwargs)
                    break
                except Exception as e:
                    from superqode.evaluation.usage_scope import current_usage_scope

                    if current_usage_scope() is not None:
                        raise
                    last_error = e
                    is_last = i == len(model_candidates) - 1
                    retryable = self._is_model_not_found_error(
                        e
                    ) or self._is_retryable_provider_transport_error(e)
                    if is_last or not retryable:
                        raise
                    continue

            if response is None and last_error is not None:
                raise last_error

            if not response:
                raise GatewayError(
                    f"No response from {provider}/{model}",
                    provider=provider,
                    model=model,
                )

            # Accumulators for end-of-stream in-band tool extraction
            # (only used when provider is a local-shaped one).
            inline_capture = provider in self._LOCAL_SHAPED_PROVIDERS
            inline_buffer: List[str] = []
            saw_native_tool_calls = False

            credited = False
            async for chunk in response:
                # Credit the budget from any usage field LiteLLM attaches
                # to the terminal stream chunk. LiteLLM typically only
                # emits ``.usage`` on the last chunk, but we guard with
                # ``credited`` so repeated echoes don't double-charge.
                if budget_for_credit is not None and not credited:
                    chunk_usage = getattr(chunk, "usage", None)
                    if chunk_usage is not None:
                        total = getattr(chunk_usage, "total_tokens", 0) or 0
                        if total > 0:
                            budget_for_credit.credit(total)
                            credited = True
                chunk_usage = getattr(chunk, "usage", None)
                usage_obj: Optional[Usage] = None
                if chunk_usage is not None:
                    prompt_tokens = int(getattr(chunk_usage, "prompt_tokens", 0) or 0)
                    completion_tokens = int(getattr(chunk_usage, "completion_tokens", 0) or 0)
                    total_tokens = int(getattr(chunk_usage, "total_tokens", 0) or 0)
                    if total_tokens <= 0:
                        total_tokens = prompt_tokens + completion_tokens
                    usage_obj = Usage(
                        prompt_tokens=prompt_tokens,
                        completion_tokens=completion_tokens,
                        total_tokens=total_tokens,
                        cached_tokens=_extract_cached_tokens(chunk_usage),
                    )
                cost_obj = None
                if self.track_costs and provider == "doubleword" and chunk_usage is not None:
                    from superqode.providers.doubleword import price_usage

                    cost_obj = price_usage(model, chunk_usage)
                elif self.track_costs and provider == "amazon" and chunk_usage is not None:
                    from superqode.providers.amazon import price_usage as price_amazon_usage

                    cost_obj = price_amazon_usage(model, chunk_usage)

                # OpenAI-compatible APIs commonly send usage in a final chunk
                # with no choices. Do not discard it just because it has no
                # text delta.
                if not chunk.choices:
                    if usage_obj is not None or cost_obj is not None:
                        yield StreamChunk(usage=usage_obj, cost=cost_obj)
                    continue

                choice = chunk.choices[0]
                delta = choice.delta

                # Extract thinking content if available (for extended thinking models)
                thinking_content = None
                if hasattr(delta, "thinking") and delta.thinking:
                    thinking_content = delta.thinking
                elif hasattr(delta, "reasoning_content") and delta.reasoning_content:
                    thinking_content = delta.reasoning_content
                elif hasattr(choice, "thinking") and choice.thinking:
                    thinking_content = choice.thinking

                # Extract content - handle Ollama JSON responses
                content = ""
                if delta and delta.content:
                    content_str = delta.content
                    # Note: In streaming mode, JSON might come in chunks, so we only parse
                    # if we have a complete JSON object (starts with { and ends with })
                    # Otherwise, we pass through the content as-is
                    if (
                        isinstance(content_str, str)
                        and content_str.strip().startswith("{")
                        and content_str.strip().endswith("}")
                    ):
                        try:
                            parsed = json.loads(content_str)
                            # Extract text from common Ollama JSON formats
                            if isinstance(parsed, dict):
                                # Try common fields in order of preference
                                content = (
                                    parsed.get("response")
                                    or parsed.get("message")
                                    or parsed.get("content")
                                    or parsed.get("text")
                                    or parsed.get("answer")
                                    or parsed.get("output")
                                    or content_str
                                )
                                # If content is still a dict, try to extract from it
                                if isinstance(content, dict):
                                    content = (
                                        content.get("content")
                                        or content.get("text")
                                        or content.get("message")
                                        or content_str
                                    )
                            else:
                                content = content_str
                        except (json.JSONDecodeError, AttributeError):
                            # Not valid JSON or can't parse, use as-is
                            content = content_str
                    else:
                        content = content_str

                stream_chunk = StreamChunk(
                    content=content,
                    role=delta.role if delta and hasattr(delta, "role") else None,
                    finish_reason=choice.finish_reason,
                    usage=usage_obj,
                    cost=cost_obj,
                    thinking_content=thinking_content,
                )

                # Handle tool calls in stream
                # Normalize tool calls (may be objects or dicts from LiteLLM)
                if delta and hasattr(delta, "tool_calls") and delta.tool_calls:
                    stream_chunk.tool_calls = self._normalize_tool_calls(delta.tool_calls)
                    if stream_chunk.tool_calls:
                        saw_native_tool_calls = True

                if inline_capture and content and not saw_native_tool_calls:
                    inline_buffer.append(content)

                # At end-of-stream for a local provider that emitted no native
                # tool_calls, scan the buffered content. If we find inline
                # tool calls, emit a synthesized terminal chunk carrying them
                # so the agent loop can act on them.
                if (
                    inline_capture
                    and choice.finish_reason
                    and not saw_native_tool_calls
                    and inline_buffer
                ):
                    full = "".join(inline_buffer)
                    _, extracted = self._extract_inline_tool_calls(full)
                    if extracted:
                        # Hand the tool calls to the loop. We do not echo the
                        # raw content again  -  earlier chunks already carried
                        # it  -  so the user sees the model's text once and the
                        # tool calls fire from the trailing chunk.
                        stream_chunk.tool_calls = extracted
                        stream_chunk.finish_reason = "tool_calls"

                yield stream_chunk

        except GatewayError:
            # Re-raise gateway errors (they're already formatted)
            raise
        except Exception as e:
            # Convert LiteLLM errors to gateway errors
            self._handle_litellm_error(e, provider, model)

    async def test_connection(
        self,
        provider: str,
        model: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Test connection to a provider."""
        provider_def = PROVIDERS.get(provider)

        if not provider_def:
            return {
                "success": False,
                "provider": provider,
                "error": f"Provider '{provider}' not found in registry",
            }

        # Use first example model if not specified
        test_model = model or (
            provider_def.example_models[0] if provider_def.example_models else None
        )

        if not test_model:
            return {
                "success": False,
                "provider": provider,
                "error": "No model specified and no example models available",
            }

        try:
            # Make a minimal test request
            response = await self.chat_completion(
                messages=[Message(role="user", content="Hi")],
                model=test_model,
                provider=provider,
                max_tokens=5,
            )

            return {
                "success": True,
                "provider": provider,
                "model": test_model,
                "response_model": response.model,
                "usage": {
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0,
                },
            }

        except GatewayError as e:
            return {
                "success": False,
                "provider": provider,
                "model": test_model,
                "error": str(e),
                "error_type": e.error_type,
            }
        except Exception as e:
            return {
                "success": False,
                "provider": provider,
                "model": test_model,
                "error": str(e),
            }
