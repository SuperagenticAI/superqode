"""First-party Z.AI (GLM) general-API routing, thinking options, and diagnostics.

This module intentionally serves Z.AI's public general API endpoints only
(``https://api.z.ai/api/paas/v4`` internationally and
``https://open.bigmodel.cn/api/paas/v4`` in China Mainland). It does not
route to Z.AI's restricted GLM Coding Plan endpoints without explicit
approval from Z.AI.
"""

from __future__ import annotations

from typing import Any, Dict, Optional
from urllib.parse import urlsplit

ZAI_PROVIDER = "zai"
ZAI_INTL_BASE = "https://api.z.ai/api/paas/v4"
ZAI_CN_BASE = "https://open.bigmodel.cn/api/paas/v4"
ZAI_REGIONS: tuple[tuple[str, str, str], ...] = (
    ("intl", "International (api.z.ai)", ZAI_INTL_BASE),
    ("cn", "China Mainland (open.bigmodel.cn)", ZAI_CN_BASE),
)

_OFFICIAL_ZAI_HOSTS = frozenset({"api.z.ai", "open.bigmodel.cn"})
_FORCED_THINKING_MODELS = frozenset({"glm-5.3", "glm-5.3-flash", "glm-5.3-flashx"})
_GLM53_EFFORT = {
    "off": "low",
    "none": "low",
    "minimal": "low",
    "low": "low",
    "medium": "high",
    "high": "high",
    "xhigh": "max",
    "max": "max",
}


def bare_model(model: str) -> str:
    """Return the normalized bare model id without provider prefix."""
    return (model or "").strip().lower().split("/")[-1]


def is_forced_thinking_model(model: str) -> bool:
    """True for GLM-5.3 family models where Z.AI rejects disabling thinking."""
    name = bare_model(model)
    return name in _FORCED_THINKING_MODELS or name.startswith("glm-5.3-")


def is_coding_plan_endpoint(base_url: str) -> bool:
    """True when a URL targets Z.AI's restricted GLM Coding Plan endpoints."""
    parts = urlsplit((base_url or "").strip())
    host = (parts.hostname or "").rstrip(".").lower()
    path = (parts.path or "").strip().lower()
    if "/api/coding" in path:
        return True
    if host in _OFFICIAL_ZAI_HOSTS and path.startswith("/api/anthropic"):
        return True
    return False


def validate_general_endpoint(base_url: str) -> str:
    """Validate a Z.AI general API endpoint (intl, China Mainland, or HTTPS proxy).

    Explicitly rejects restricted GLM Coding Plan endpoints so users do not
    accidentally violate Z.AI's Coding Plan client restrictions.
    """
    raw = (base_url or "").strip().rstrip("/")
    if not raw or len(raw) > 512 or any(char.isspace() for char in raw):
        raise ValueError(
            "Enter a valid Z.AI general API endpoint such as "
            f"{ZAI_INTL_BASE} (International) or {ZAI_CN_BASE} (China Mainland)."
        )
    parts = urlsplit(raw)
    host = (parts.hostname or "").rstrip(".").lower()
    if (
        parts.scheme not in {"http", "https"}
        or not host
        or parts.username is not None
        or parts.query
        or parts.fragment
    ):
        raise ValueError(
            "Enter a valid Z.AI general API endpoint without embedded credentials or query parameters."
        )
    if is_coding_plan_endpoint(raw):
        raise ValueError(
            "GLM Coding Plan endpoints (/api/coding/paas/v4 or /api/anthropic) are restricted "
            "to Z.AI-approved coding tools. Use the Z.AI General API endpoint instead: "
            f"{ZAI_INTL_BASE} (International) or {ZAI_CN_BASE} (China Mainland)."
        )
    if host in _OFFICIAL_ZAI_HOSTS:
        if parts.scheme != "https" or parts.path.rstrip("/") != "/api/paas/v4":
            expected = ZAI_INTL_BASE if host == "api.z.ai" else ZAI_CN_BASE
            raise ValueError(f"Z.AI general API on {host} uses {expected}.")
        return f"https://{host}/api/paas/v4"
    return raw


def zai_reasoning_options(model: str, level: Optional[str]) -> Dict[str, Any]:
    """Translate SuperQode's reasoning_effort into Z.AI Chat Completions options.

    - ``glm-5.3`` / ``glm-5.3-flash`` / ``glm-5.3-flashx`` enforce thinking
      (cannot be disabled), support ``low | high | max`` effort, and enable
      preserved thinking (``clear_thinking: false``) for multi-turn coding
      continuity and cache reuse.
    - ``glm-5.2`` supports ``enabled``/``disabled`` and ``reasoning_effort``.
    - Earlier GLM models toggle ``thinking.type`` only.
    """
    if not level:
        return {}
    normalized = level.strip().lower()
    if normalized not in {"off", "none", "minimal", "low", "medium", "high", "xhigh", "max"}:
        return {}

    name = bare_model(model)
    if is_forced_thinking_model(name):
        return {
            "extra_body": {"thinking": {"type": "enabled", "clear_thinking": False}},
            "reasoning_effort": _GLM53_EFFORT[normalized],
        }

    is_off = normalized in {"off", "none"}
    thinking_type = "disabled" if is_off else "enabled"
    result: Dict[str, Any] = {"extra_body": {"thinking": {"type": thinking_type}}}
    if name == "glm-5.2":
        result["reasoning_effort"] = (
            "none" if is_off else ("low" if normalized == "minimal" else normalized)
        )
    return result


def explain_zai_failure(provider: str, error_text: str, base_url: str = "") -> Optional[str]:
    """Return actionable guidance for common Z.AI general API configuration errors."""
    if provider != ZAI_PROVIDER:
        return None
    text = error_text or ""
    lowered = text.lower()

    if base_url and is_coding_plan_endpoint(base_url):
        return (
            "ZAI_API_BASE points to a GLM Coding Plan endpoint, which is restricted to "
            "Z.AI-approved coding tools. Switch to the General API endpoint "
            f"({ZAI_INTL_BASE} for International or {ZAI_CN_BASE} for China Mainland) "
            "with a Z.AI General API key."
        )

    if ("thinking" in lowered and "disabled" in lowered) or "cannot disable thinking" in lowered:
        return (
            "GLM-5.3 and GLM-5.3-Flash require thinking mode to stay enabled. "
            "Use reasoning_effort set to low, high, or max."
        )

    if (
        "1113" in text
        or "insufficient balance" in lowered
        or "no resource package" in lowered
        or "recharge" in lowered
    ):
        return (
            "This Z.AI General API account has insufficient balance or no active API credit package. "
            "Note that GLM Coding Plan subscriptions do not cover requests sent to /api/paas/v4."
        )

    auth_failed = (
        "401" in text
        or "403" in text
        or "invalid api" in lowered
        or "authentication" in lowered
        or "unauthorized" in lowered
        or "forbidden" in lowered
    )
    if auth_failed:
        return (
            "Z.AI rejected this API key or endpoint pair. Use a General API key matching your region: "
            f"{ZAI_INTL_BASE} (International, z.ai) or {ZAI_CN_BASE} (China Mainland, open.bigmodel.cn). "
            "GLM Coding Plan keys are separate and are not interchangeable with /api/paas/v4."
        )
    return None


def zai_region_label(base_url: str) -> str:
    """Return a short human label for a Z.AI General API endpoint."""
    normalized = (base_url or "").strip().rstrip("/") or ZAI_INTL_BASE
    if normalized == ZAI_CN_BASE:
        return "China Mainland (open.bigmodel.cn)"
    if normalized == ZAI_INTL_BASE:
        return "International (api.z.ai)"
    return normalized


def check_zai_connection(
    api_key: str,
    base_url: str = "",
    *,
    timeout: float = 12.0,
) -> Dict[str, Any]:
    """Verify a Z.AI General API key and regional endpoint with a zero-token GET /models probe."""
    import httpx

    cleaned_key = (api_key or "").strip()
    try:
        endpoint = validate_general_endpoint(base_url or ZAI_INTL_BASE)
    except ValueError as exc:
        return {
            "ready": False,
            "state": "invalid-endpoint",
            "endpoint": (base_url or ZAI_INTL_BASE).strip(),
            "message": str(exc),
        }

    region = zai_region_label(endpoint)
    if not cleaned_key:
        return {
            "ready": False,
            "state": "missing-credential",
            "endpoint": endpoint,
            "region": region,
            "message": "Enter or save a Z.AI General API key first.",
        }

    url = f"{endpoint}/models"
    try:
        with httpx.Client(timeout=timeout) as client:
            response = client.get(
                url,
                headers={
                    "Authorization": f"Bearer {cleaned_key}",
                    "Accept": "application/json",
                },
            )
    except httpx.HTTPError as exc:
        return {
            "ready": False,
            "state": "unreachable",
            "endpoint": endpoint,
            "region": region,
            "message": f"Could not reach {region} ({type(exc).__name__}). Check network access.",
        }

    if response.status_code >= 400:
        detail = ""
        try:
            body = response.json()
            if isinstance(body, dict):
                err = body.get("error")
                if isinstance(err, dict):
                    detail = f"{err.get('code', '')} {err.get('message', '')}".strip()
                elif err:
                    detail = str(err)
                elif body.get("msg"):
                    detail = str(body["msg"])
        except ValueError:
            detail = (response.text or "")[:240]
        if cleaned_key:
            detail = detail.replace(cleaned_key, "[redacted]")
        hint = explain_zai_failure(ZAI_PROVIDER, f"HTTP {response.status_code} {detail}", endpoint)
        return {
            "ready": False,
            "state": "auth-error" if response.status_code in (401, 403) else "error",
            "status_code": response.status_code,
            "endpoint": endpoint,
            "region": region,
            "message": hint
            or f"Z.AI returned HTTP {response.status_code}: {detail or 'request failed'}",
        }

    model_ids: list[str] = []
    try:
        payload = response.json()
        if isinstance(payload, dict) and isinstance(payload.get("data"), list):
            for entry in payload["data"]:
                if isinstance(entry, dict) and entry.get("id"):
                    model_ids.append(str(entry["id"]))
    except ValueError:
        pass

    lowered = {m.lower() for m in model_ids}
    has_glm53 = any(m.startswith("glm-5.3") for m in lowered)
    suffix = (
        " · GLM-5.3 ready"
        if has_glm53
        else (f" · {len(model_ids)} models available" if model_ids else " · General API reachable")
    )
    return {
        "ready": True,
        "state": "connected",
        "endpoint": endpoint,
        "region": region,
        "models_count": len(model_ids),
        "has_glm53": has_glm53,
        "message": f"Connected to Z.AI {region}{suffix}",
    }
