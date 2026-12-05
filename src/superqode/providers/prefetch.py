"""Load provider model lists and Doubleword prices in the background at startup.

Nothing here blocks. SuperQode opens at its normal speed. Pickers for keyed
providers answer from cache, and expired entries refresh in the background
(see ``live_models`` and ``doubleword``). Providers without a key are skipped.

``SUPERQODE_MODEL_PREFETCH`` picks the behaviour:

* ``startup`` (default): every provider with a key is listed in the background
  as SuperQode starts, and Doubleword's prices load at the same time.
* ``on-demand``: nothing is fetched at startup. A provider is listed the first
  time it is opened, and Doubleword prices load on demand or in the background
  on the first Doubleword request. ``off``, ``lazy``, and ``0`` mean the same.
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Mapping, Optional

_ON_DEMAND = {"on-demand", "ondemand", "on_demand", "lazy", "off", "0", "false", "no"}
_MAX_WORKERS = 8
# grok-cli spawns a CLI to read its token; never run that at startup.
_SKIPPED = {"grok-cli"}


def prefetch_mode() -> str:
    """``startup`` or ``on-demand``."""
    value = os.environ.get("SUPERQODE_MODEL_PREFETCH", "").strip().lower()
    return "on-demand" if value in _ON_DEMAND else "startup"


def catalog_route(provider_id: str, api_key: Optional[str] = None):
    """``(definition, key)`` when this provider's own /models can be listed, else ``None``.

    The same rule Connect uses: a hosted OpenAI-compatible route with a base
    URL and a key. Local servers and Model Studio routes are excluded.
    """
    from .dynamic import provider_api_key, resolve_provider_def
    from .model_studio import STUDIO_PROVIDERS, TOKEN_PLAN_PROVIDER
    from .registry import ProviderTier

    definition = resolve_provider_def(provider_id)
    if (
        definition is None
        or not definition.default_base_url
        or definition.tier == ProviderTier.LOCAL
        or provider_id in STUDIO_PROVIDERS
        or provider_id == TOKEN_PLAN_PROVIDER
    ):
        return None
    key = (api_key or "").strip()
    if not key:
        try:
            key = provider_api_key(definition) or ""
        except Exception:  # noqa: BLE001 - a broken auth file is not fatal here
            key = ""
    if not key:
        return None
    return definition, key


def _warm_one(provider_id: str, api_key: Optional[str]) -> None:
    route = catalog_route(provider_id, api_key)
    if route is None:
        return
    definition, key = route
    from .dynamic import resolve_base_url

    base_url = resolve_base_url(definition) or definition.default_base_url
    if provider_id == "doubleword":
        from .doubleword import load_prices

        # One request warms both the Connect picker and the cost tariffs.
        load_prices(key, base_url, force=True)
        return
    from .live_models import cached_openai_model_ids

    cached_openai_model_ids(provider_id, base_url, key)


def prefetch_provider_catalogs(
    credentials: Optional[Mapping[str, str]] = None,
    *,
    force: bool = False,
    wait: bool = False,
) -> Optional[threading.Thread]:
    """List every keyed provider on background threads and return immediately.

    ``credentials`` adds keys the caller holds (the Mac app's saved keys) on
    top of environment variables and ``~/.superqode`` auth. Does nothing in
    ``on-demand`` mode unless ``force`` is set. ``wait`` is for tests.
    """
    if not force and prefetch_mode() == "on-demand":
        return None
    from .registry import PROVIDERS

    saved = {str(k): str(v) for k, v in (credentials or {}).items() if v}
    provider_ids = [pid for pid in dict.fromkeys([*PROVIDERS, *saved]) if pid not in _SKIPPED]

    def run() -> None:
        with ThreadPoolExecutor(
            max_workers=_MAX_WORKERS, thread_name_prefix="superqode-prefetch"
        ) as pool:
            for provider_id in provider_ids:
                pool.submit(_safe_warm, provider_id, saved.get(provider_id))

    thread = threading.Thread(target=run, name="superqode-model-prefetch", daemon=True)
    thread.start()
    if wait:
        thread.join()
    return thread


def prefetch_provider(provider_id: str, api_key: Optional[str] = None) -> None:
    """Warm one provider in the background, e.g. right after its key is saved."""
    if provider_id in _SKIPPED or prefetch_mode() == "on-demand":
        return
    threading.Thread(
        target=_safe_warm,
        args=(provider_id, api_key),
        name=f"superqode-prefetch-{provider_id}",
        daemon=True,
    ).start()


def _safe_warm(provider_id: str, api_key: Optional[str]) -> None:
    try:
        _warm_one(provider_id, api_key)
    except Exception:  # noqa: BLE001 - prefetch is best-effort
        pass


__all__ = [
    "catalog_route",
    "prefetch_mode",
    "prefetch_provider",
    "prefetch_provider_catalogs",
]
